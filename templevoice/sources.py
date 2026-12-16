"""Audio sources. Each one is an async iterator of 16 kHz mono float32 chunks.

  temple     the Temple wearable over Bluetooth LE (needs the decoder found by `sniff`/`guess`)
  mic        any microphone the OS sees (laptop mic, AirPods, a Bluetooth headset)
  macaccel   the MacBook's own accelerometer (the @whyvanamali trick; demo quality only)
  wav        replay a WAV file (testing)
  sim        a simulated Temple: speech -> fake skull vibration -> BLE packets -> decoder
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import AsyncIterator, Callable, Optional

import numpy as np
from scipy import signal

from .dsp import TARGET_SR, AccelToAudio, StreamResampler, resample
from .packets import Layout, PacketDecoder, encode_frames

log = logging.getLogger("temple-voice")
Chunk = np.ndarray


def read_wav(path: str) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


async def wav_source(path: str, realtime: bool = False, chunk_ms: int = 30, tail_silence: float = 1.0,
                     lead_silence: float = 0.5) -> AsyncIterator[Chunk]:
    x, sr = read_wav(path)
    x = resample(x, sr)
    # a little silence on both sides, so the VAD can measure the background and close the last utterance
    x = np.concatenate([np.zeros(int(TARGET_SR * lead_silence), np.float32), x, np.zeros(int(TARGET_SR * tail_silence), np.float32)])
    n = TARGET_SR * chunk_ms // 1000
    for i in range(0, len(x), n):
        yield x[i:i + n]
        await asyncio.sleep(chunk_ms / 1000 if realtime else 0)


async def mic_source(device=None, chunk_ms: int = 30) -> AsyncIterator[Chunk]:
    import sounddevice as sd
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    info = sd.query_devices(device, "input")
    sr = int(info["default_samplerate"])
    rs = StreamResampler(sr)
    log.info("mic: %s @ %d Hz", info["name"], sr)

    def cb(indata, frames, t, status):
        loop.call_soon_threadsafe(q.put_nowait, indata[:, 0].copy())

    with sd.InputStream(device=device, channels=1, samplerate=sr, blocksize=sr * chunk_ms // 1000, dtype="float32", callback=cb):
        while True:
            y = rs(await q.get())
            if len(y):
                yield y


# ----------------------------------------------------------------------------- Temple (BLE)
async def temple_source(cfg: dict, on_status: Optional[Callable[[str], None]] = None) -> AsyncIterator[Chunk]:
    """Connect to Temple, subscribe to the vibration characteristic(s), yield speech audio.

    cfg keys (see config.example.toml):
        name / address     how to find the device
        characteristics    list of notify characteristic UUIDs that carry samples
        sample_rate        accelerometer rate in Hz (per axis)
        sensors            number of 3-axis sensors in each frame (Temple: 2)
        enable_writes      optional list of {char, hex} writes that switch streaming on
        decoder            Layout fields (header, dtype, channels, ...)
    """
    from bleak import BleakClient, BleakScanner

    say = on_status or (lambda s: log.info(s))
    layout = Layout.from_dict(cfg.get("decoder", {}))
    sensors = int(cfg.get("sensors", max(1, layout.channels // 3)))
    axes = layout.channels // sensors
    chars = cfg.get("characteristics") or []
    if not chars:
        raise SystemExit("temple: no characteristics configured. Run `temple-voice sniff` first (see docs/REVERSE_ENGINEERING.md).")
    while True:  # reconnect forever
        dev = None
        if cfg.get("address"):
            dev = await BleakScanner.find_device_by_address(cfg["address"], timeout=15)
        if dev is None:
            name = (cfg.get("name") or "temple").lower()
            dev = await BleakScanner.find_device_by_filter(lambda d, ad: name in ((d.name or ad.local_name or "").lower()), timeout=15)
        if dev is None:
            say("temple: not found, is it on and not connected to the phone app? retrying")
            await asyncio.sleep(3)
            continue
        q: asyncio.Queue = asyncio.Queue()
        decs = {c.lower(): PacketDecoder(layout) for c in chars}
        conv = AccelToAudio(cfg.get("sample_rate", 3200), sensors=sensors, axes=axes, highpass=cfg.get("highpass", 80))
        gone = asyncio.Event()
        try:
            async with BleakClient(dev, disconnected_callback=lambda _: gone.set()) as cl:
                say(f"temple: connected to {dev.name} ({dev.address})")
                for w in cfg.get("enable_writes", []):
                    await cl.write_gatt_char(w["char"], bytes.fromhex(w["hex"]), response=w.get("response", True))
                for c in chars:
                    def handler(_, data: bytearray, c=c.lower()):
                        q.put_nowait((c, bytes(data)))
                    await cl.start_notify(c, handler)
                last = time.time()
                while not gone.is_set():
                    try:
                        c, data = await asyncio.wait_for(q.get(), 1.0)
                    except asyncio.TimeoutError:
                        if time.time() - last > 5:
                            say("temple: connected but no data for 5 s (wrong characteristic, or streaming needs an enable write)")
                            last = time.time()
                        continue
                    last = time.time()
                    frames = decs[c](data)
                    if len(chars) > 1:   # one characteristic per sensor: only the first drives output
                        if c != chars[0].lower():
                            continue
                    y = conv(frames)
                    if len(y):
                        yield y
        except Exception as e:  # noqa: BLE001  (BLE stacks raise many kinds)
            say(f"temple: link dropped ({e.__class__.__name__}: {e}); reconnecting")
        await asyncio.sleep(1)


# ----------------------------------------------------------------------------- MacBook accelerometer
async def macaccel_source(decimation: int = 1, chunk_ms: int = 50) -> AsyncIterator[Chunk]:
    """Live audio from the MacBook's own IMU (needs sudo, Apple Silicon M2+).

    The SPU accelerometer tops out around 800 Hz, so it only sees vibration below
    ~400 Hz. That is enough to detect *that* you are talking (good as a voice
    activity trigger), not enough for Whisper to read words. @whyvanamali got words
    out by playing audio 40x slower so it fit under the sensor's limit; see
    `temple-voice vanamali-demo` for that experiment.
    """
    from macimu import IMU
    imu = IMU(accel=True, gyro=False, decimation=decimation)
    imu.start()
    try:
        await asyncio.sleep(0.5)
        sr = imu.effective_sample_rate() or 800.0
        conv = AccelToAudio(sr, sensors=1, axes=3, highpass=min(80, sr * 0.1))
        while True:
            s = imu.read_accel()
            if s:
                y = conv(np.array([[p.x, p.y, p.z] for p in s]))
                if len(y):
                    yield y
            await asyncio.sleep(chunk_ms / 1000)
    finally:
        imu.stop()


# ----------------------------------------------------------------------------- simulator
def simulate_skull_vibration(speech: np.ndarray, sr: int, accel_sr: int = 3200, sensors: int = 2,
                             snr_db: float = 25.0, seed: int = 0) -> np.ndarray:
    """Very rough model of what Temple's accelerometers would see while you talk.

    Speech through bone is low-passed (the skull damps highs), lands mostly on one
    axis per sensor, and sits on top of gravity (~1 g), head motion (< 5 Hz) and
    sensor noise. Returns (n, sensors*3) frames in units of g.
    """
    rng = np.random.default_rng(seed)
    x = resample(speech, sr, accel_sr).astype(np.float64)
    sos = signal.butter(2, min(1800, accel_sr * 0.45), "low", fs=accel_sr, output="sos")
    x = signal.sosfilt(sos, x)
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.02          # voice vibration ~ 20 mg peak
    n = len(x)
    t = np.arange(n) / accel_sr
    out = []
    p_sig = np.mean(x ** 2) + 1e-12
    for k in range(sensors):
        d = rng.normal(size=3); d /= np.linalg.norm(d)   # direction the skull moves this sensor
        g = rng.normal(size=3); g /= np.linalg.norm(g)   # where gravity points for this sensor
        head = 0.05 * np.sin(2 * np.pi * (0.4 + 0.3 * k) * t)[:, None] * rng.normal(size=3)
        noise = rng.normal(scale=np.sqrt(p_sig / 10 ** (snr_db / 10)), size=(n, 3))
        sgn = 1 if k % 2 == 0 else -1                     # the second sensor may be mounted flipped
        out.append(g[None, :] * 1.0 + head + sgn * x[:, None] * d[None, :] + noise)
    return np.concatenate(out, axis=1)


async def sim_source(path: str, accel_sr: int = 8000, layout: Optional[Layout] = None, frames_per_packet: int = 20,
                     drop_rate: float = 0.0, realtime: bool = False, tail_silence: float = 1.0, snr_db: float = 25.0,
                     conceal: bool = True, seed: int = 0) -> AsyncIterator[Chunk]:
    """Feed a WAV through: fake skull vibration -> BLE packets -> the *same* decoder + DSP as temple_source."""
    layout = layout or Layout(header=2, dtype="i16", channels=6, scale=1 / 8192, seq_offset=0, seq_size=2)
    speech, sr = read_wav(path)
    speech = np.concatenate([speech, np.zeros(int(sr * tail_silence), np.float32)])
    frames = simulate_skull_vibration(speech, sr, accel_sr, sensors=layout.channels // 3, snr_db=snr_db, seed=seed)
    dec = PacketDecoder(layout, conceal=conceal)
    conv = AccelToAudio(accel_sr, sensors=layout.channels // 3, axes=3)
    rng = np.random.default_rng(seed + 1)
    for i, s in enumerate(range(0, len(frames), frames_per_packet)):
        pkt = encode_frames(frames[s:s + frames_per_packet], layout, seq=i)
        if drop_rate and rng.random() < drop_rate:
            continue
        y = conv(dec(pkt))
        if len(y):
            yield y
        await asyncio.sleep(frames_per_packet / accel_sr if realtime else 0)
    tail = conv.flush()
    if len(tail):
        yield tail


def make_source(kind: str, cfg: dict, **kw) -> AsyncIterator[Chunk]:
    if kind == "temple":
        return temple_source(cfg.get("temple", {}), **kw)
    if kind == "mic":
        return mic_source(cfg.get("mic", {}).get("device"))
    if kind == "macaccel":
        return macaccel_source()
    if kind == "wav":
        return wav_source(kw["path"], realtime=kw.get("realtime", False))
    if kind == "sim":
        t = cfg.get("temple", {})
        lay = Layout.from_dict(t["decoder"]) if t.get("decoder") else None
        return sim_source(kw["path"], accel_sr=t.get("sample_rate", 8000), layout=lay, realtime=kw.get("realtime", False))
    raise SystemExit(f"unknown source {kind!r} (temple, mic, macaccel, wav, sim)")
