"""Cut a continuous 16 kHz stream into utterances (start of speech -> pause).

Energy based with an adaptive noise floor: no model download, and it works the same
on mic audio and on accelerometer-derived audio (whose noise floor is different).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from .dsp import TARGET_SR


@dataclass
class Utterance:
    audio: np.ndarray
    start: float   # seconds since stream start
    end: float


class EnergyVAD:
    def __init__(self, frame_ms: int = 30, start_db: float = 9.0, stop_db: float = 5.0, min_speech_ms: int = 250,
                 hang_ms: int = 700, pre_roll_ms: int = 600, max_utt_s: float = 30.0, floor_db: float = -70.0):
        self.fn = TARGET_SR * frame_ms // 1000
        self.frame_s = frame_ms / 1000
        self.start_db, self.stop_db = start_db, stop_db
        self.min_frames = max(1, min_speech_ms // frame_ms)
        self.win = deque(maxlen=self.min_frames * 3 // 2 + 2)   # speech start = enough loud frames in this window
        self.hang = max(1, hang_ms // frame_ms)
        self.pre = deque(maxlen=max(1, pre_roll_ms // frame_ms))
        self.max_frames = int(max_utt_s / self.frame_s)
        self.noise = None
        self.floor_db = floor_db
        self.buf = np.zeros(0, np.float32)
        self.t = 0.0
        self.active = False
        self.frames: list[np.ndarray] = []
        self.loud = 0
        self.quiet = 0
        self.t0 = 0.0
        self.level_db = -100.0
        self.hist = deque(maxlen=int(6.0 / self.frame_s))   # last ~6 s of frame levels

    def _db(self, f: np.ndarray) -> float:
        return 10 * np.log10(np.mean(f.astype(np.float64) ** 2) + 1e-12)

    def push(self, x: np.ndarray) -> list[Utterance]:
        out = []
        self.buf = np.concatenate([self.buf, x])
        while len(self.buf) >= self.fn:
            f, self.buf = self.buf[: self.fn], self.buf[self.fn:]
            u = self._frame(f)
            if u is not None:
                out.append(u)
        return out

    def _frame(self, f: np.ndarray):
        db = self._db(f)
        self.level_db = db
        self.hist.append(db)
        # noise floor = a low percentile of the last few seconds: follows changing background
        # (and an upstream auto-gain) whether or not someone is talking
        if len(self.hist) >= 10:
            self.noise = max(self.floor_db, float(np.percentile(self.hist, 10)))
        elif self.noise is None:
            self.noise = max(db, self.floor_db)
        t = self.t
        self.t += self.frame_s
        if not self.active:
            self.pre.append(f)
            self.win.append(db > self.noise + self.start_db)
            if self.win[-1]:
                self.loud = sum(self.win)
                if self.loud >= self.min_frames * 3 // 4:
                    self.active = True
                    self.frames = list(self.pre)
                    self.t0 = t - (len(self.pre) - 1) * self.frame_s
                    self.quiet = 0
                    self.win.clear()
            return None
        self.frames.append(f)
        if db < self.noise + self.stop_db:
            self.quiet += 1
        else:
            self.quiet = 0
        if self.quiet >= self.hang or len(self.frames) >= self.max_frames:
            return self._close(t)
        return None

    def _close(self, t: float) -> Utterance:
        audio = np.concatenate(self.frames)
        self.active, self.frames, self.loud, self.quiet = False, [], 0, 0
        self.pre.clear()
        return Utterance(audio, self.t0, t + self.frame_s)

    def flush(self) -> list[Utterance]:
        if self.active and len(self.frames) > self.min_frames:
            return [self._close(self.t)]
        return []
