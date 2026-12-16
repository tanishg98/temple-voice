"""End-to-end tests. Needs the fixtures and a sherpa Whisper model:

    bash scripts/get_models.sh            # whisper base.en + a Piper voice (GitHub releases)
    python scripts/make_fixtures.py models/vits-piper-en_US-lessac-medium tests/fixtures
    pytest -q
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
from fake_rocketizer import State, serve  # noqa: E402

from templevoice import ble_tools  # noqa: E402
from templevoice.app import Loop  # noqa: E402
from templevoice.commands import parse  # noqa: E402
from templevoice.dsp import AccelToAudio, StreamResampler, resample  # noqa: E402
from templevoice.packets import Layout, PacketDecoder, encode_frames  # noqa: E402
from templevoice.recorder import Recorder  # noqa: E402
from templevoice.rocketizer import Rocketizer  # noqa: E402
from templevoice.sources import sim_source, wav_source  # noqa: E402
from templevoice.vad import EnergyVAD  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(__file__))
FIX = os.path.join(ROOT, "tests", "fixtures")
MODEL = os.environ.get("TV_SHERPA_MODEL", next((p for p in (os.path.join(ROOT, "models", f"sherpa-onnx-whisper-{m}") for m in ("small.en", "base.en")) if os.path.isdir(p)), ""))
need_audio = pytest.mark.skipif(not (os.path.exists(os.path.join(FIX, "session.wav")) and os.path.isdir(MODEL)),
                                reason="run scripts/get_models.sh and scripts/make_fixtures.py first")


@pytest.fixture(scope="module")
def engine():
    from templevoice.stt import SherpaWhisper
    return SherpaWhisper(MODEL)


def words(s):
    return set("".join(ch if ch.isalnum() else " " for ch in s.lower()).split())


# ------------------------------------------------------------------ unit
def test_stream_resampler_matches_offline():
    for sr in (800, 3200, 8000, 44100, 48000):
        x = np.random.default_rng(0).normal(size=sr).astype(np.float32)
        rs = StreamResampler(sr)
        i, parts = 0, []
        for n in np.random.default_rng(1).integers(1, 400, 10000):
            if i >= len(x):
                break
            parts.append(rs(x[i:i + n]))
            i += n
        parts.append(rs.flush())
        y, ref = np.concatenate(parts), resample(x, sr)
        assert len(y) == len(ref)
        assert np.allclose(y, ref, atol=1e-5)


@pytest.mark.parametrize("dt", ["i16", "i24", "i32", "f32"])
@pytest.mark.parametrize("endian", ["little", "big"])
def test_packet_roundtrip(dt, endian):
    lay = Layout(header=3, footer=1, dtype=dt, endian=endian, channels=6, scale=1 / 4096, seq_offset=0, seq_size=2)
    fr = np.round(np.random.default_rng(0).normal(size=(50, 6)) * 4096) / 4096
    dec = PacketDecoder(lay)
    out = np.concatenate([dec(encode_frames(fr[i:i + 10], lay, seq=k)) for k, i in enumerate(range(0, 50, 10))])
    assert np.allclose(out, fr, atol=1e-6)
    assert dec.dropped == 0


def test_packet_drop_counter():
    lay = Layout(header=2, channels=3, seq_offset=0, seq_size=2)
    dec = PacketDecoder(lay)
    for k in (0, 1, 2, 5, 6):
        dec(encode_frames(np.zeros((4, 3)), lay, seq=k))
    assert dec.dropped == 2


def test_accel_dsp_recovers_tone():
    sr = 8000
    t = np.arange(sr * 2) / sr
    tone = 0.01 * np.sin(2 * np.pi * 440 * t)
    g = np.array([0.0, 0.0, 1.0])
    d1, d2 = np.array([0.6, 0.8, 0.0]), np.array([0.0, 0.6, -0.8])
    fr = np.concatenate([g + 0.05 * np.sin(2 * np.pi * 0.5 * t)[:, None] + tone[:, None] * d1,
                         g - tone[:, None] * d2], axis=1)
    conv = AccelToAudio(sr, sensors=2)
    y = np.concatenate([conv(fr[i:i + 37]) for i in range(0, len(fr), 37)])
    f = np.fft.rfftfreq(len(y[8000:]), 1 / 16000)
    spec = np.abs(np.fft.rfft(y[8000:]))
    assert abs(f[np.argmax(spec)] - 440) < 5


def test_vad_splits_utterances():
    sr = 16000
    rng = np.random.default_rng(0)
    noise = lambda s: rng.normal(scale=0.002, size=int(sr * s)).astype(np.float32)  # noqa: E731
    burst = lambda s: (0.2 * np.sin(2 * np.pi * 200 * np.arange(int(sr * s)) / sr)).astype(np.float32)  # noqa: E731
    x = np.concatenate([noise(1), burst(1), noise(1.2), burst(0.8), noise(1.5)])
    v = EnergyVAD()
    us = [u for i in range(0, len(x), 480) for u in v.push(x[i:i + 480])] + v.flush()
    assert len(us) == 2
    # starts include up to 0.6 s of pre-roll, so the first syllable is never clipped
    assert -0.7 < us[0].start - 1.0 < 0.2 and -0.7 < us[1].start - 3.2 < 0.2


@pytest.mark.parametrize("heard,intent", [
    ("Rocketizer, how many shipments are stuck in Patna today?", "ask"),
    ("Rocket timer, what's our RTO?", "ask"),
    ("rocketizer stop recording", "stop_recording"),
    ("Rocketizer starts recording weekly courier review.", "start_recording"),
    ("Hey Rocket, record this meeting called pricing sync", "start_recording"),
    ("Rocketizer, summarize the recording.", "summarize"),
    ("Rocketizer, remember that Bluedart has a strike on Friday.", "remember"),
    ("Rocketizer.", "wake_only"),
])
def test_parse(heard, intent):
    assert parse(heard).intent == intent


@pytest.mark.parametrize("heard", ["I think we should move the review to Thursday.", "Shiprocket had a good quarter.", "The rocket launched."])
def test_no_false_wake(heard):
    assert parse(heard) is None


def test_rocketizer_client():
    srv = serve()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    r = Rocketizer(base, "nikhil")
    ok, msg = r.health()
    assert ok and "Demo Admin" in msg
    steps = []
    a = r.ask("what is the RTO rate", on_step=steps.append)
    assert a.ok and "what is the RTO rate" in a.text and len(steps) == 2
    assert State.asks[-1]["channel"] == "voice" and State.asks[-1]["user_id"] == "nikhil"
    assert r.remember("call Sameer").ok
    srv.shutdown()


# ------------------------------------------------------------------ audio (needs models)
@need_audio
@pytest.mark.parametrize("name", ["ask", "chatter", "note1", "stoprec", "summary"])
def test_simulated_temple_transcribes(engine, name):
    """Speech -> fake skull vibration (2 sensors, 8 kHz) -> BLE packets -> decoder -> DSP -> Whisper."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from make_fixtures import PHRASES
    async def collect(src):
        return np.concatenate([c async for c in src])
    want = words(PHRASES[name])
    got = words(engine.transcribe(asyncio.run(collect(sim_source(os.path.join(FIX, name + ".wav"))))))
    assert len(want & got) / len(want) >= 0.6, got


@need_audio
def test_guess_finds_layout(tmp_path):
    true = Layout(header=3, dtype="i16", endian="little", channels=6, scale=1 / 8192, seq_offset=0, seq_size=2)
    dump = ble_tools.simulate_dump(os.path.join(FIX, "ask.wav"), str(tmp_path / "d.jsonl"), layout=true, accel_sr=8000)
    rows = ble_tools.report(dump)
    assert rows[0][1].startswith("0000fff1")             # the voice characteristic ranks first
    res = ble_tools.guess(dump, out_dir=str(tmp_path / "g"), quiet=True)
    best = res[0]["layout"]
    assert (best.header, best.dtype, best.endian, best.channels) == (3, "i16", "little", 6)
    assert abs(res[0]["sample_rate"] - 8000) < 200


@need_audio
@pytest.mark.parametrize("source", ["wav", "sim"])
def test_end_to_end_session(engine, tmp_path, source):
    srv = serve()
    State.asks.clear(); State.memory.clear()
    rocket = Rocketizer(f"http://127.0.0.1:{srv.server_address[1]}", "nikhil")
    rec = Recorder(str(tmp_path), record_all=True)
    loop = Loop(engine, rocket, rec)
    path = os.path.join(FIX, "session.wav")
    src = wav_source(path) if source == "wav" else sim_source(path)
    asyncio.run(loop.run(src))
    rec.close()
    srv.shutdown()
    intents = [e.intent for e in loop.events if e.kind == "command" and e.intent != "wake_only"]   # in the order heard
    assert sorted(e.intent for e in loop.events if e.kind == "answer") == sorted(intents)            # every command answered
    assert intents == ["ask", "start_recording", "stop_recording", "summarize", "remember", "ask"], [(e.kind, e.intent, e.text[:60]) for e in loop.events]
    # the plain chatter was transcribed but triggered nothing
    assert any("Thursday" in e.text for e in loop.events if e.kind == "heard")
    # questions reached Rocketizer, the summary carried the recorded notes, the follow-up after a bare wake word was sent
    qs = [a["q"] for a in State.asks]
    assert "Patna" in qs[0] or "stuck" in qs[0]
    assert "pickup" in qs[1].lower() and "manager tomorrow" in qs[1].lower()
    assert "rto" in qs[2].lower()
    assert "strike on friday" in State.memory[0]["text"].lower()
    # files on disk
    d = rec.dir
    cmds = [json.loads(line) for line in open(os.path.join(d, "commands.jsonl"))]
    assert all(os.path.exists(os.path.join(d, c["clip"])) for c in cmds)
    md = [f for f in os.listdir(os.path.join(d, "recordings")) if f.endswith(".md")]
    note = open(os.path.join(d, "recordings", md[0])).read()
    assert "pickup" in note.lower() and "manager tomorrow" in note.lower() and "stop recording" not in note.lower()
    import soundfile as sf
    info = sf.info(os.path.join(d, "session.wav"))
    assert info.duration > 30


# ------------------------------------------------------------------ added: loss concealment, Hinglish, word fix-ups
def test_packet_loss_is_filled_to_keep_time():
    lay = Layout(header=2, channels=3, seq_offset=0, seq_size=2)
    dec = PacketDecoder(lay)
    n = 0
    for k in (0, 1, 2, 5, 6):                      # packets 3 and 4 lost
        n += len(dec(encode_frames(np.ones((4, 3)) * k, lay, seq=k)))
    assert dec.dropped == 2 and n == 7 * 4         # 2 x 4 frames filled in
    dec2 = PacketDecoder(lay, conceal=False)
    assert sum(len(dec2(encode_frames(np.ones((4, 3)), lay, seq=k))) for k in (0, 1, 2, 5, 6)) == 5 * 4


@pytest.mark.parametrize("heard,intent", [
    ("Rocketizer, recording, start.", "start_recording"),
    ("Rocketizer recording shuru karo", "start_recording"),
    ("Rocketizer, recording band karo", "stop_recording"),
    ("Rocketizer, yaad rakhna ki Friday ko Bluedart strike hai", "remember"),
    ("रोकेटाइजर आज पटना में कितने शिपमेंट अटके हैं", "ask"),
])
def test_hinglish(heard, intent):
    assert parse(heard).intent == intent


def test_corrections():
    from templevoice.vocab import Corrector
    f = Corrector({"tushar": "Tushar"})
    assert f("Del Haveri and Expressbee's in Putna") == "Delhivery and Xpressbees in Patna"
    assert f("which pink codes have high rto") == "which pincodes have high RTO"
    assert f("Rocket timer, call the career manager") == "Rocketizer, call the courier manager"
    assert f("our delivery partners and career guidance") == "our delivery partners and career guidance"   # real words untouched
    assert f("ask tushar") == "ask Tushar"


def test_no_false_wake_on_corpus():
    """Near-miss sentences (Rocky, rocket, docket size, recognizer, organizer...) must never wake it."""
    lines = [x.strip() for x in open(os.path.join(os.path.dirname(__file__), "wake_negatives.txt")) if x.strip() and not x.startswith("#")]
    woke = [x for x in lines if parse(x) is not None]
    assert not woke, woke


@pytest.mark.parametrize("heard,intent,rest", [
    ("Rachitizer stop recording.", "stop_recording", "stop recording."),
    ("rocket-tizer repeat that", "repeat", "repeat that"),
    ("Rocky Ties, what is our RTO rate this week?", "ask", "what is our RTO rate this week?"),
    ("Rocketizer notes that the Ekart pickup moves to 4 p.m.", "remember", ""),
    ("Rocketizer, Hansel.", "cancel", ""),
    ("Rocketizer, records is meeting called pricing sync.", "start_recording", ""),
])
def test_misheard_commands(heard, intent, rest):
    c = parse(heard)
    assert c.intent == intent
    if rest:
        assert c.text == rest
