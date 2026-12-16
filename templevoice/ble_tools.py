"""Reverse-engineering helpers for the Temple's Bluetooth LE link.

  scan      list nearby BLE devices (find Temple's name / address)
  explore   connect and dump every service, characteristic and readable value
  sniff     subscribe to every notify characteristic, record raw packets while you
            stay silent and then talk, and rank which characteristic carries voice
  guess     try many byte layouts on a sniff dump; rank them, write a WAV per guess
            so you can listen, and print the [temple] config block for the winner
"""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import os
import time
from collections import defaultdict

import numpy as np
from scipy import signal

from .dsp import AccelToAudio
from .packets import DTYPES, Layout, PacketDecoder


# ----------------------------------------------------------------------------- live tools (need bleak + a radio)
async def scan(seconds: float = 10.0, filt: str = ""):
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    rows = []
    for addr, (d, ad) in found.items():
        name = d.name or ad.local_name or ""
        if filt and filt.lower() not in name.lower():
            continue
        rows.append((ad.rssi, name, addr, ad.service_uuids, {k: v.hex() for k, v in ad.manufacturer_data.items()}))
    rows.sort(key=lambda r: -r[0])
    for rssi, name, addr, su, md in rows:
        mark = "  <== Temple?" if "temple" in name.lower() else ""
        print(f"{rssi:>4} dBm  {name or '(no name)':28} {addr}{mark}")
        if su:
            print(f"          services: {', '.join(su)}")
        if md:
            print(f"          manufacturer data: {md}")
    if not rows:
        print("Nothing found. Is Bluetooth on, and has Terminal been allowed Bluetooth access (System Settings > Privacy & Security > Bluetooth)?")
    return rows


async def _connect(target: str):
    from bleak import BleakClient, BleakScanner
    dev = await BleakScanner.find_device_by_address(target, timeout=15)
    if dev is None:
        dev = await BleakScanner.find_device_by_filter(lambda d, ad: target.lower() in (d.name or ad.local_name or "").lower(), timeout=15)
    if dev is None:
        raise SystemExit(f"Could not find {target!r}. Run `temple-voice scan`, and close the Temple phone app (BLE devices usually allow one connection).")
    return BleakClient(dev), dev


async def explore(target: str, out: str = "dumps/gatt.json"):
    cl, dev = await _connect(target)
    tree = {"name": dev.name, "address": dev.address, "services": []}
    async with cl:
        for s in cl.services:
            sv = {"uuid": s.uuid, "description": s.description, "characteristics": []}
            print(f"[service] {s.uuid}  {s.description}")
            for c in s.characteristics:
                cv = {"uuid": c.uuid, "handle": c.handle, "properties": c.properties, "description": c.description}
                val = ""
                if "read" in c.properties:
                    try:
                        b = bytes(await cl.read_gatt_char(c))
                        cv["value_hex"] = b.hex()
                        txt = b.decode("utf-8", "ignore")
                        val = f" = {b.hex()[:48]}" + (f"  ({txt!r})" if txt.isprintable() and txt else "")
                    except Exception as e:  # noqa: BLE001
                        val = f" (read failed: {e.__class__.__name__})"
                print(f"   [char] {c.uuid}  {','.join(c.properties)}{val}")
                sv["characteristics"].append(cv)
            tree["services"].append(sv)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    json.dump(tree, open(out, "w"), indent=2)
    print(f"\nsaved {out}")
    return tree


async def sniff(target: str, silent_s: float = 6, talk_s: float = 8, out: str | None = None, writes: list[dict] | None = None):
    cl, dev = await _connect(target)
    out = out or f"dumps/sniff-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    phase = {"p": "settle"}
    t0 = time.time()
    f = open(out, "w")

    def handler(c):
        def h(_, data: bytearray):
            f.write(json.dumps({"t": round(time.time() - t0, 5), "c": c, "p": phase["p"], "b": base64.b64encode(bytes(data)).decode()}) + "\n")
        return h

    async with cl:
        subs = []
        for s in cl.services:
            for c in s.characteristics:
                if "notify" in c.properties or "indicate" in c.properties:
                    try:
                        await cl.start_notify(c, handler(c.uuid))
                        subs.append(c.uuid)
                    except Exception as e:  # noqa: BLE001
                        print(f"  could not subscribe {c.uuid}: {e}")
        print(f"subscribed to {len(subs)} characteristics: {', '.join(subs)}")
        for w in writes or []:
            await cl.write_gatt_char(w["char"], bytes.fromhex(w["hex"]), response=w.get("response", True))
            print(f"  wrote {w['hex']} to {w['char']}")
        await asyncio.sleep(1)
        phase["p"] = "silent"
        print(f"\n>>> Stay SILENT and still for {silent_s:.0f} seconds ...")
        await asyncio.sleep(silent_s)
        phase["p"] = "talk"
        print(f">>> Now TALK continuously for {talk_s:.0f} seconds (count from one to thirty, normal voice) ...")
        await asyncio.sleep(talk_s)
        phase["p"] = "end"
    f.close()
    print(f"\nsaved {out}\n")
    report(out)
    return out


# ----------------------------------------------------------------------------- offline analysis
def load_dump(path: str) -> dict[str, list[tuple[float, str, bytes]]]:
    by = defaultdict(list)
    for line in open(path):
        j = json.loads(line)
        by[j["c"]].append((j["t"], j["p"], base64.b64decode(j["b"])))
    return by


def report(path: str):
    by = load_dump(path)
    if not by:
        print("No notifications at all. Temple may need an 'enable streaming' write first: see docs/REVERSE_ENGINEERING.md, step 4.")
        return []
    rows = []
    for c, pk in by.items():
        ts = [t for t, _, _ in pk]
        dur = max(ts[-1] - ts[0], 1e-3)
        lens = [len(b) for _, _, b in pk]

        def var(ph):
            bs = [np.frombuffer(b, np.uint8).astype(float) for _, p, b in pk if p == ph]
            return float(np.mean([x.std() for x in bs])) if bs else 0.0
        ratio = (var("talk") + 1e-6) / (var("silent") + 1e-6)
        rows.append((len(pk) / dur * np.mean(lens), c, len(pk) / dur, int(np.median(lens)), ratio))
    rows.sort(reverse=True)
    print(f"{'characteristic':40} {'pkt/s':>7} {'bytes/s':>9} {'len':>5} {'talk/silent':>11}")
    for bps, c, pps, ln, ratio in rows:
        flag = "  <== likely voice" if bps > 2000 and ratio > 1.05 else ""
        print(f"{c:40} {pps:7.1f} {bps:9.0f} {ln:5d} {ratio:11.2f}{flag}")
    print("\nA voice stream is the high-rate one (thousands of bytes/s) whose bytes vary more while you talk.")
    return rows


def _score(frames: np.ndarray, phases: np.ndarray) -> tuple[float, float]:
    """(smoothness, talk/silent band energy). Right layouts give smooth, correlated channels."""
    if len(frames) < 64:
        return -1, 0
    x = frames - np.median(frames, axis=0)
    d = np.diff(x, axis=0)
    # lag-1 autocorrelation of each channel: real accelerometer data is strongly correlated
    ac = []
    for k in range(x.shape[1]):
        v = x[:, k]
        if v.std() < 1e-9:
            ac.append(0.0)
            continue
        ac.append(float(np.corrcoef(v[:-1], v[1:])[0, 1]))
    smooth = float(np.nanmean(ac))
    # outlier test: wrong byte alignment produces huge random jumps
    jump = float(np.median(np.abs(d)) / (np.median(np.abs(x)) + 1e-9))
    smooth -= 0.1 * min(jump, 5)
    hp = signal.sosfilt(signal.butter(2, 0.05, "high", output="sos"), x, axis=0)
    e_t = hp[phases == "talk"].var() if (phases == "talk").any() else 0
    e_s = hp[phases == "silent"].var() if (phases == "silent").any() else 0
    return smooth, float((e_t + 1e-12) / (e_s + 1e-12))


def guess(path: str, char: str | None = None, out_dir: str = "dumps/guesses", top: int = 5, engine=None, quiet: bool = False):
    by = load_dump(path)
    if char is None:  # busiest characteristic
        char = max(by, key=lambda c: sum(len(b) for _, _, b in by[c]))
    pk = by[char]
    ts = np.array([t for t, _, _ in pk])
    dur = max(ts[-1] - ts[0], 1e-3)
    lens = np.array([len(b) for _, _, b in pk])
    L = int(np.median(lens))
    cands = []
    for hdr, ftr, dt, en, ch in itertools.product(range(0, 9), (0, 1, 2, 4), ("i16", "i24", "i32", "f32"), ("little", "big"), (1, 2, 3, 6, 9, 12)):
        body = L - hdr - ftr
        w = DTYPES[dt]
        if body <= 0 or body % (w * ch):
            continue
        lay = Layout(header=hdr, footer=ftr, dtype=dt, endian=en, channels=ch)
        dec = PacketDecoder(lay)
        fr, ph = [], []
        for _, p, b in pk:
            f = dec(b)
            fr.append(f)
            ph += [p] * len(f)
        F = np.concatenate(fr) if fr else np.zeros((0, ch))
        if dt == "f32" and (not np.isfinite(F).all() or (len(F) and np.abs(F).max() > 1e6)):
            continue
        sm, ratio = _score(F, np.array(ph))
        # many layouts look smooth on oversampled data (an i32 read of i16 samples just skips every other one),
        # so among near-ties prefer the simplest: narrowest sample type, fewest channels, shortest header
        cands.append({"layout": lay, "smooth": sm, "ratio": ratio, "frames": F, "phases": np.array(ph),
                      "score": sm + 0.15 * np.log10(min(max(ratio, 1e-3), 10)) - 0.004 * hdr - 0.004 * ftr - 0.002 * ch - 0.01 * DTYPES[dt], "sr": len(F) / dur})
    cands.sort(key=lambda c: -c["score"])
    os.makedirs(out_dir, exist_ok=True)
    import soundfile as sf
    res = []
    for i, c in enumerate(cands[:top]):
        lay = c["layout"]
        sensors = lay.channels // 3 if lay.channels % 3 == 0 else lay.channels
        axes = 3 if lay.channels % 3 == 0 else 1
        sr = int(round(c["sr"]))
        conv = AccelToAudio(c["sr"], sensors=sensors, axes=axes)
        audio = np.concatenate([conv(c["frames"]), conv.flush()])
        wav = os.path.join(out_dir, f"guess{i + 1}_{lay.dtype}{lay.endian[0]}e_h{lay.header}_f{lay.footer}_x{lay.channels}.wav")
        sf.write(wav, audio, 16000)
        ti = np.flatnonzero(c["phases"] == "talk")
        talk = audio[int(ti[0] / max(sr, 1) * 16000):] if len(ti) else audio   # just the talking part
        text = engine.transcribe(talk) if engine else ""
        res.append({"rank": i + 1, "layout": lay, "sample_rate": sr, "smooth": round(c["smooth"], 3), "talk_silent": round(c["ratio"], 2),
                    "wav": wav, "text": text})
        if not quiet:
            print(f"#{i + 1} {lay.describe():34} ~{sr} Hz  smooth={c['smooth']:.3f}  talk/silent={c['ratio']:.1f}  -> {wav}")
            if text:
                print(f"     heard: {text!r}")
    if res and not quiet:
        b = res[0]
        L0 = b["layout"]
        print("\nPaste this into config.toml (then listen to the WAVs; pick another rank if #1 sounds wrong):\n")
        print(config_block(char, L0, b["sample_rate"]))
    return res


def config_block(char: str, L: Layout, sr: int) -> str:
    sensors = L.channels // 3 if L.channels % 3 == 0 else 1
    return (f"[temple]\ncharacteristics = [\"{char}\"]\nsample_rate = {sr}\nsensors = {sensors}\n\n"
            f"[temple.decoder]\nheader = {L.header}\nfooter = {L.footer}\ndtype = \"{L.dtype}\"\nendian = \"{L.endian}\"\nchannels = {L.channels}\n")


def simulate_dump(speech_wav: str, out: str, char: str = "0000fff1-0000-1000-8000-00805f9b34fb", layout: Layout | None = None,
                  accel_sr: int = 8000, frames_per_packet: int = 20, silent_s: float = 4.0, seed: int = 0):
    """Write a sniff-style dump as if Temple streamed `speech_wav` (for testing `guess` without hardware)."""
    from .packets import encode_frames
    from .sources import read_wav, simulate_skull_vibration
    layout = layout or Layout(header=3, dtype="i16", endian="little", channels=6, scale=1 / 8192, seq_offset=0, seq_size=2)
    speech, sr = read_wav(speech_wav)
    x = np.concatenate([np.zeros(int(sr * silent_s), np.float32), speech])
    frames = simulate_skull_vibration(x, sr, accel_sr, sensors=max(1, layout.channels // 3), seed=seed)
    n_sil = int(silent_s * accel_sr)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w") as f:
        # a second, slow "battery / status" characteristic, like real devices have
        for i in range(int((len(frames) / accel_sr))):
            f.write(json.dumps({"t": float(i), "c": "00002a19-0000-1000-8000-00805f9b34fb", "p": "silent", "b": base64.b64encode(bytes([87])).decode()}) + "\n")
        for i, s in enumerate(range(0, len(frames), frames_per_packet)):
            pkt = encode_frames(frames[s:s + frames_per_packet], layout, seq=i)
            if len(pkt) != len(encode_frames(frames[:frames_per_packet], layout)):
                break
            t = s / accel_sr
            f.write(json.dumps({"t": round(t, 5), "c": char, "p": "silent" if s < n_sil else "talk", "b": base64.b64encode(pkt).decode()}) + "\n")
    return out
