"""The live loop: audio source -> utterances -> text -> wake word -> Rocketizer -> log.

Audio keeps flowing (and being recorded) while a transcription or a Rocketizer call is
in progress: transcription runs in a worker thread, commands run as their own tasks.
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable, Optional

import numpy as np

from .commands import Command, parse
from .recorder import Recorder
from .rocketizer import Rocketizer
from .stt import Engine
from .vocab import Corrector
from .vad import EnergyVAD, Utterance

log = logging.getLogger("temple-voice")

# Whisper invents these on silence / noise; drop them when they are the whole utterance
HALLUCINATIONS = {"you", "thank you", "thanks for watching", "thank you for watching", "bye", "okay", "so", "the end", "uh", "um", ""}


def is_noise(text: str, dur: float) -> bool:
    t = re.sub(r"[^a-z ]", "", text.lower()).strip()
    return t in HALLUCINATIONS or (dur < 0.6 and len(t.split()) <= 1)


@dataclass
class Event:
    kind: str           # heard | command | answer | status
    text: str
    intent: str = ""
    at: float = 0.0
    lag: float = 0.0    # seconds from end of speech to this event


@dataclass
class Loop:
    engine: Engine
    rocket: Rocketizer
    recorder: Recorder
    wake: list[str] = field(default_factory=lambda: ["rocketizer", "hey rocketizer", "ok rocketizer", "hey rocket"])
    speak: bool = False
    arm_seconds: float = 8.0
    vad_kw: dict = field(default_factory=dict)
    out: Callable[[Event], None] = lambda e: None
    corrections: dict = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)

    def __post_init__(self):
        self.vad = EnergyVAD(**self.vad_kw)
        self.armed_until = -1.0
        self.last_answer = ""
        self.tasks: set[asyncio.Task] = set()
        self.q: asyncio.Queue = asyncio.Queue()
        self.fix = Corrector(self.corrections)
        self.t_end: dict[float, float] = {}   # utterance end (stream s) -> wall clock when it was cut

    def emit(self, kind, text, intent="", at=0.0, end=None):
        lag = time.monotonic() - self.t_end[end] if end in self.t_end else 0.0
        e = Event(kind, text, intent, at, round(lag, 2))
        self.events.append(e)
        self.out(e)

    # ------------------------------------------------------------------ speech output
    def say(self, text: str):
        if not self.speak or not text:
            return
        if shutil.which("say"):          # macOS
            subprocess.Popen(["say", "-r", "200", text[:600]])
        elif shutil.which("espeak-ng"):
            subprocess.Popen(["espeak-ng", text[:600]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ------------------------------------------------------------------ main
    async def run(self, source: AsyncIterator[np.ndarray]):
        worker = asyncio.create_task(self._worker())
        try:
            async for chunk in source:
                self.recorder.audio(chunk)
                for u in self.vad.push(chunk):
                    self.t_end[u.end] = time.monotonic()
                    await self.q.put(u)
            for u in self.vad.flush():
                await self.q.put(u)
        finally:
            await self.q.put(None)
            await worker
            if self.tasks:
                await asyncio.gather(*self.tasks, return_exceptions=True)

    async def _worker(self):
        loop = asyncio.get_running_loop()
        while True:
            u: Optional[Utterance] = await self.q.get()
            if u is None:
                return
            text = self.fix((await loop.run_in_executor(None, self.engine.transcribe, u.audio)).strip())
            if is_noise(text, u.end - u.start):
                continue
            armed = u.start <= self.armed_until
            cmd = parse(text, self.wake, require_wake=not armed)
            clip = self.recorder.utterance(u.audio, u.start, u.end, text, cmd.intent if cmd else None)
            if cmd is None:
                self.emit("heard", text, at=u.start, end=u.end)
                continue
            self.armed_until = -1.0
            self.emit("command", cmd.text or "(listening)", cmd.intent, at=u.start, end=u.end)
            t = asyncio.create_task(self._handle(cmd, u, clip))
            self.tasks.add(t)
            t.add_done_callback(self.tasks.discard)

    async def _handle(self, cmd: Command, u: Utterance, clip: str):
        loop = asyncio.get_running_loop()
        rec = self.recorder
        at = u.start
        ms = 0
        if cmd.intent == "wake_only":
            self.armed_until = u.end + self.arm_seconds
            self.say("Yes?")
            return  # not logged as a command; the next utterance is
        if cmd.intent == "start_recording":
            title = rec.start_recording(cmd.title, u.end)
            ans = f"Recording started: {title}."
        elif cmd.intent == "stop_recording":
            r = rec.stop_recording(at)
            ans = f"Recording saved: {r['title']}, {len(r['lines'])} lines." if r else "Nothing was recording."
        elif cmd.intent == "remember":
            a = await loop.run_in_executor(None, rec_remember, self.rocket, cmd.text)
            ans = a
        elif cmd.intent == "summarize":
            r = rec.last_recording or (rec.stop_recording(at) if rec.rec else None)
            if not r or not r["text"].strip():
                ans = "There is no recording to summarise yet."
            else:
                q = ("Summarise these notes from a meeting I recorded by voice, then list action items with owners if named. "
                     f"Title: {r['title']}.\n\n" + r["text"][:6000])
                t0 = time.time()
                a = await loop.run_in_executor(None, self.rocket.ask, q)
                ans, ms = a.text, int((time.time() - t0) * 1000)
        elif cmd.intent == "repeat":
            ans = self.last_answer or "Nothing to repeat yet."
        elif cmd.intent == "cancel":
            ans = "Okay."
        else:
            t0 = time.time()
            a = await loop.run_in_executor(None, self.rocket.ask, cmd.text)
            ans, ms = a.text, int((time.time() - t0) * 1000)
        self.last_answer = ans if cmd.intent not in ("repeat", "cancel") else self.last_answer
        rec.command(at, cmd.intent, cmd.heard, ans, clip, ms)
        self.emit("answer", ans, cmd.intent, at=at, end=u.end)
        self.say(ans)


def rec_remember(rocket: Rocketizer, text: str) -> str:
    a = rocket.remember(text)
    return a.text
