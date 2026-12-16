"""Turn skull-vibration (accelerometer) samples into speech audio that Whisper can read.

Temple, like other bone-conduction voice pickups, does not have a microphone. It has
accelerometers pressed against the temple. When you talk, your skull vibrates, and the
accelerometers see that vibration as a tiny, fast acceleration on top of gravity and
head movement. This module does the streaming clean-up:

  1. high-pass each axis (drops gravity, head nods, walking: everything under ~80 Hz)
  2. project the 3 axes onto the direction that carries the most vibration
     (the skull moves mostly along one axis; which one depends on how it is worn)
  3. fuse the two sensors (sign-aligned average: the shared voice adds up, the
     independent sensor noise partly cancels)
  4. optional low-shelf / tilt so it sounds less "boomy" (bone conduction is bass-heavy)
  5. slow automatic gain so quiet speech is still loud enough
  6. resample to 16 kHz mono float32, which every STT engine here expects

Everything is stateful so it can run chunk by chunk on a live stream.
"""
from __future__ import annotations

import numpy as np
from fractions import Fraction

from scipy import signal

TARGET_SR = 16000


def resample(x: np.ndarray, sr_in: int, sr_out: int = TARGET_SR) -> np.ndarray:
    """Polyphase resample a 1-D float array."""
    if sr_in == sr_out or len(x) == 0:
        return x.astype(np.float32, copy=False)
    g = np.gcd(int(sr_in), int(sr_out))
    return signal.resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


class StreamResampler:
    """Chunk-safe polyphase resampler (overlap-save), so chunk edges do not click.

    Keeps `pad` input samples of already-emitted context on the left and holds back
    the newest `pad` samples until more input arrives (they need right context).
    Input is consumed in multiples of `down` so every boundary maps to a whole
    output sample and nothing drifts over hours of streaming.
    """

    def __init__(self, sr_in: float, sr_out: int = TARGET_SR, pad: int = 96, max_den: int = 1000):
        self.sr_in, self.sr_out = int(round(sr_in)), int(sr_out)
        # measured rates are often odd (8003 Hz); a small ratio keeps the filter short and the
        # latency low, at a pitch/speed error well under 1 %
        fr = Fraction(self.sr_out, self.sr_in).limit_denominator(max_den)
        self.up, self.down = fr.numerator, fr.denominator
        self.pad = self.down * int(np.ceil(pad / self.down))
        self.ctx = np.zeros(self.pad, np.float32)   # emitted context (starts as silence)
        self.pending = np.zeros(0, np.float32)      # received, not yet emitted

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.up == self.down:
            return np.asarray(x, np.float32)
        new = np.concatenate([self.pending, np.asarray(x, np.float32)])
        n_emit = ((len(new) - self.pad) // self.down) * self.down
        if n_emit <= 0:
            self.pending = new
            return np.zeros(0, np.float32)
        buf = np.concatenate([self.ctx, new])
        y = signal.resample_poly(buf, self.up, self.down)
        a = self.pad * self.up // self.down
        b = (self.pad + n_emit) * self.up // self.down
        self.ctx = buf[self.pad + n_emit - self.pad: self.pad + n_emit]
        self.pending = new[n_emit:]
        return y[a:b].astype(np.float32)

    def flush(self) -> np.ndarray:
        if self.up == self.down or not len(self.pending):
            return np.zeros(0, np.float32)
        tail = np.concatenate([self.pending, np.zeros(self.pad + self.down, np.float32)])
        n = len(self.pending)
        self.pending = np.zeros(0, np.float32)
        out = self(tail)
        return out[: n * self.up // self.down]


class AccelToAudio:
    """Streaming converter: (n, sensors*3) accelerometer frames -> 16 kHz mono speech.

    sr:        accelerometer sample rate in Hz (per axis)
    sensors:   how many 3-axis accelerometers are interleaved in each frame (Temple: 2)
    highpass:  cut-off in Hz for removing gravity / motion
    lowpass:   cut-off in Hz (defaults to just under Nyquist)
    """

    def __init__(self, sr: float, sensors: int = 1, axes: int = 3, highpass: float = 80.0,
                 lowpass: float | None = None, target_sr: int = TARGET_SR, agc: bool = True, tilt: bool = True):
        self.sr, self.sensors, self.axes = float(sr), sensors, axes
        self.ch = sensors * axes
        nyq = self.sr / 2
        hp = min(highpass, nyq * 0.4)
        lp = min(lowpass or nyq * 0.92, nyq * 0.95)
        self.sos = signal.butter(4, [hp, lp], btype="band", fs=self.sr, output="sos")
        self.zi = None   # filter state, primed from the first frame (see __call__)
        # running covariance per sensor, to find the axis the voice lives on
        self.cov = [np.eye(axes) * 1e-12 for _ in range(sensors)]
        self.dirs = [np.eye(axes)[0] for _ in range(sensors)]
        self.xc = None   # running cross-correlation between sensors (polarity)
        self.env = 1e-12
        self.nf = None
        self.max_noise = 10 ** (-45 / 20)
        self.tilt = tilt
        if tilt:  # gentle pre-emphasis: bone conduction is heavy in low frequencies
            self.pre_b, self.pre_a = np.array([1.0, -0.85]), np.array([1.0])
            self.pre_zi = np.zeros(1)
        self.agc = agc
        self.gain = 0.0
        self.rs = StreamResampler(self.sr, target_sr)

    def _alpha(self, n: int, tau: float) -> float:
        """Smoothing weight for n new samples with time constant tau seconds (chunk-size independent)."""
        return 1.0 - float(np.exp(-n / (self.sr * tau)))

    def _project(self, k: int, x: np.ndarray) -> np.ndarray:
        """Project one sensor's axes onto its dominant vibration direction (tracked over ~1 s)."""
        if len(x):
            c = x.T @ x / len(x)
            a = self._alpha(len(x), 1.0)
            self.cov[k] = (1 - a) * self.cov[k] + a * c
        w, v = np.linalg.eigh(self.cov[k])
        d = v[:, -1]
        if d @ self.dirs[k] < 0:  # keep the sign stable between chunks
            d = -d
        self.dirs[k] = d
        return x @ d

    def __call__(self, frames: np.ndarray) -> np.ndarray:
        frames = np.asarray(frames, dtype=np.float64)
        if frames.ndim == 1:
            frames = frames[:, None]
        if frames.shape[0] == 0:
            return np.zeros(0, np.float32)
        if frames.shape[1] != self.ch:
            raise ValueError(f"expected {self.ch} channels per frame, got {frames.shape[1]}")
        if self.zi is None:
            # start the filter as if the first sample had always been there; otherwise
            # gravity (~1 g) arrives as a huge step and the auto-gain takes seconds to recover
            self.zi = signal.sosfilt_zi(self.sos)[:, :, None] * frames[0][None, None, :]
        y, self.zi = signal.sosfilt(self.sos, frames, axis=0, zi=self.zi)
        mono = []
        for k in range(self.sensors):
            mono.append(self._project(k, y[:, k * self.axes:(k + 1) * self.axes]) if self.axes > 1 else y[:, k])
        if len(mono) > 1:
            # polarity of each sensor relative to sensor 0, tracked over ~1 s (not per packet)
            if self.xc is None:
                self.xc = np.zeros(len(mono))
            a = self._alpha(len(mono[0]), 1.0)
            for i in range(1, len(mono)):
                self.xc[i] = (1 - a) * self.xc[i] + a * float(np.mean(mono[0] * mono[i]))
                if self.xc[i] < 0:
                    mono[i] = -mono[i]
            s = np.mean(mono, axis=0)
        else:
            s = mono[0]
        if self.tilt:
            s, self.pre_zi = signal.lfilter(self.pre_b, self.pre_a, s, zi=self.pre_zi)
        if self.agc and len(s):
            # envelope follower on sample counts: fast attack (~10 ms), slow release (~6 s)
            pk = float(np.max(np.abs(s)))
            a = self._alpha(len(s), 0.01 if pk > self.env else 6.0)
            self.env = max((1 - a) * self.env + a * pk, 1e-12)
            # noise floor: drops at once to a quieter chunk, rises slowly (~10 s)
            rms = float(np.sqrt(np.mean(s ** 2))) + 1e-15
            self.nf = rms if (self.nf is None or rms < self.nf) else self.nf + self._alpha(len(s), 10.0) * (rms - self.nf)
            want = min(0.5 / self.env, self.max_noise / self.nf)   # never lift the background above ~-45 dBFS
            b = self._alpha(len(s), 0.05)
            self.gain = want if self.gain == 0 else (1 - b) * self.gain + b * want
            s = np.clip(s * self.gain, -1.0, 1.0)
        return np.clip(self.rs(s.astype(np.float32)), -1.0, 1.0)

    def flush(self) -> np.ndarray:
        return np.clip(self.rs.flush(), -1.0, 1.0)
