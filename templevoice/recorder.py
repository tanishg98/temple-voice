"""Everything heard is kept on the laptop, per session:

sessions/2026-12-16_1030/
  session.wav            the whole stream (16 kHz mono), if record_all = true
  transcript.jsonl       one line per utterance: time, text, and the command it triggered
  commands.jsonl         each command, what Rocketizer answered, and the audio clip of it
  clips/0007.wav         audio of each utterance (so a command can be re-heard later)
  recordings/<title>.md  "Rocketizer, start recording ..." blocks: timestamped notes + .wav
  README.md              a readable log of the session, written as it goes
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from typing import Optional

import numpy as np
import soundfile as sf

from .dsp import TARGET_SR


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50] or "recording"


class Recorder:
    def __init__(self, root: str = "sessions", record_all: bool = True, keep_clips: bool = True, clock=time.time):
        self.clock = clock
        self.started = clock()
        self.dir = os.path.join(root, datetime.fromtimestamp(self.started).strftime("%Y-%m-%d_%H%M%S"))
        os.makedirs(os.path.join(self.dir, "clips"), exist_ok=True)
        os.makedirs(os.path.join(self.dir, "recordings"), exist_ok=True)
        self.full = sf.SoundFile(os.path.join(self.dir, "session.wav"), "w", TARGET_SR, 1, "PCM_16") if record_all else None
        self.keep_clips = keep_clips
        self.n = 0
        self.rec: Optional[dict] = None
        self.last_recording: Optional[dict] = None
        self.pending_heading = ""
        self._md("# Voice session " + datetime.fromtimestamp(self.started).strftime("%d %b %Y, %H:%M") + "\n")

    def _md(self, s: str):
        with open(os.path.join(self.dir, "README.md"), "a") as f:
            f.write(s + "\n")

    def _jl(self, name: str, obj: dict):
        with open(os.path.join(self.dir, name), "a") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def stamp(self, t: float) -> str:
        return datetime.fromtimestamp(self.started + t).strftime("%H:%M:%S")

    def audio(self, chunk: np.ndarray):
        if self.full is not None:
            self.full.write(chunk)
        if self.rec is not None:
            self.rec["wav"].write(chunk)

    def utterance(self, audio: np.ndarray, start: float, end: float, text: str, intent: str | None = None) -> str:
        self.n += 1
        clip = ""
        if self.keep_clips:
            clip = os.path.join("clips", f"{self.n:04d}.wav")
            sf.write(os.path.join(self.dir, clip), audio, TARGET_SR, subtype="PCM_16")
        self._jl("transcript.jsonl", {"n": self.n, "at": self.stamp(start), "start": round(start, 2), "end": round(end, 2),
                                      "text": text, "command": intent, "clip": clip})
        if self.rec is not None and intent is None:
            self.rec["lines"].append((self.stamp(start), text))
        if intent is None and self.rec is None:
            self._md(f"- {self.stamp(start)} {text}")
        return clip

    def command(self, at: float, intent: str, heard: str, answer: str, clip: str, ms: int = 0):
        self._jl("commands.jsonl", {"at": self.stamp(at), "intent": intent, "heard": heard, "answer": answer, "clip": clip, "ms": ms})
        self._md(f"\n**{self.stamp(at)} command ({intent})**: {heard}\n\n> " + answer.replace("\n", "\n> ") + f"\n\n_audio: {clip}_\n")
        if self.pending_heading:
            self._md(self.pending_heading)
            self.pending_heading = ""

    def start_recording(self, title: str, at: float) -> str:
        if self.rec is not None:
            self.stop_recording(at)
        title = title or "Recording " + self.stamp(at)
        name = f"{self.stamp(at).replace(':', '')}-{_slug(title)}"
        wav = sf.SoundFile(os.path.join(self.dir, "recordings", name + ".wav"), "w", TARGET_SR, 1, "PCM_16")
        self.rec = {"title": title, "name": name, "at": self.stamp(at), "lines": [], "wav": wav}
        self.pending_heading = f"\n## Recording: {title} (started {self.stamp(at)})\n"   # written after the command that started it
        return title

    def stop_recording(self, at: float) -> Optional[dict]:
        r = self.rec
        if r is None:
            return None
        r["wav"].close()
        body = "\n".join(f"- {ts} {tx}" for ts, tx in r["lines"]) or "_(nothing was said)_"
        path = os.path.join(self.dir, "recordings", r["name"] + ".md")
        with open(path, "w") as f:
            f.write(f"# {r['title']}\n\n{r['at']} to {self.stamp(at)}\n\nAudio: {r['name']}.wav\n\n{body}\n")
        self._md(body + f"\n\n_(recording ended {self.stamp(at)}, saved to recordings/{r['name']}.md)_\n")
        self.last_recording = {"title": r["title"], "path": path, "text": "\n".join(tx for _, tx in r["lines"]), "lines": r["lines"]}
        self.rec = None
        return self.last_recording

    def close(self):
        if self.rec is not None:
            self.stop_recording(self.clock() - self.started)
        if self.full is not None:
            self.full.close()
