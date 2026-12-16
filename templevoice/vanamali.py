"""Re-run @whyvanamali's MacBook experiment (Apple Silicon M2+ MacBook, needs sudo).

What he showed: the MacBook's hidden accelerometer (Bosch IMU behind the Sensor
Processing Unit, ~800 samples/s) can "hear" sound through the chassis, so a laptop
can capture voice without the microphone, which is Temple's idea (voice from
vibration, not air).

The catch: 800 samples/s only captures vibration below ~400 Hz, and speech needs
roughly 300 to 3400 Hz. So the experiment plays the speech `factor` times slower
(40x puts 4 kHz down at 100 Hz) through the laptop's own speakers, records the
chassis vibration, then speeds the recording back up `factor` times and gives it to
Whisper.

That proves the physics, but it is not live: a 3-second sentence takes 2 minutes. For
live commands use Temple itself (`--source temple`) or a mic.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time

import numpy as np
import soundfile as sf
from scipy import signal

from .dsp import TARGET_SR, resample


def slow_down(x: np.ndarray, sr: int, factor: int) -> np.ndarray:
    """Return audio that, played at `sr`, is `factor` times slower and lower."""
    return signal.resample_poly(x, factor, 1).astype(np.float32)


def speed_up(accel: np.ndarray, accel_sr: float, factor: int) -> tuple[np.ndarray, int]:
    """Accelerometer trace recorded during slowed playback -> normal-speed audio at 16 kHz."""
    x = accel - np.mean(accel)
    sos = signal.butter(2, 1.0, "high", fs=accel_sr, output="sos")   # drop drift; speech now sits at 2.5-100 Hz
    x = signal.sosfilt(sos, x)
    sr_fast = int(round(accel_sr * factor))
    y = resample(x.astype(np.float32), sr_fast, TARGET_SR)
    return (y / (np.max(np.abs(y)) + 1e-9) * 0.9).astype(np.float32), sr_fast


def run(text_or_wav: str, factor: int = 40, engine=None, out_dir: str = "dumps/vanamali"):
    from macimu import IMU
    os.makedirs(out_dir, exist_ok=True)
    if os.path.exists(text_or_wav):
        x, sr = sf.read(text_or_wav, dtype="float32", always_2d=True)
        x = x.mean(axis=1)
    else:  # synthesize with macOS `say`
        tmp = os.path.join(tempfile.mkdtemp(), "say.wav")
        subprocess.run(["say", "-o", tmp, "--data-format=LEI16@16000", text_or_wav], check=True)
        x, sr = sf.read(tmp, dtype="float32")
    slow = slow_down(x, sr, factor)
    slow_path = os.path.join(out_dir, "slowed.wav")
    sf.write(slow_path, slow / (np.max(np.abs(slow)) + 1e-9) * 0.95, sr)
    print(f"playing {len(x) / sr:.1f}s of speech {factor}x slower ({len(slow) / sr:.0f}s). Keep the laptop still, volume at max.")
    imu = IMU(accel=True, gyro=False, decimation=1)
    imu.start()
    time.sleep(0.5)
    imu.read_accel_timed()
    player = shutil.which("afplay") or "afplay"
    subprocess.run([player, slow_path], check=True)
    time.sleep(0.5)
    s = imu.read_accel_timed()
    imu.stop()
    t = np.array([p.t for p in s])
    a = np.array([[p.x, p.y, p.z] for p in s])
    acc_sr = (len(t) - 1) / (t[-1] - t[0])
    # strongest axis (the one the speaker cone shakes)
    hp = signal.sosfilt(signal.butter(2, 1.0, "high", fs=acc_sr, output="sos"), a - a.mean(0), axis=0)
    ax = int(np.argmax(hp.var(axis=0)))
    audio, sr_fast = speed_up(a[:, ax], acc_sr, factor)
    out = os.path.join(out_dir, "recovered.wav")
    sf.write(out, audio, TARGET_SR)
    print(f"accelerometer ran at {acc_sr:.0f} Hz on axis {'xyz'[ax]}; sped up {factor}x -> {out}")
    if engine:
        print("Whisper heard:", repr(engine.transcribe(audio)))
    return out
