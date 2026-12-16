"""temple-voice command line.

  temple-voice doctor                 check Python packages, Bluetooth, STT model, Rocketizer
  temple-voice scan                   find the Temple over Bluetooth
  temple-voice explore <name|addr>    list its services and characteristics
  temple-voice sniff <name|addr>      record raw packets while silent, then talking; rank characteristics
  temple-voice guess <dump.jsonl>     work out the byte layout; write WAVs to listen to; print config
  temple-voice listen                 live transcription only (no commands)
  temple-voice run                    the full thing: listen, wake word, Rocketizer, recordings
  temple-voice vanamali-demo "text"   the MacBook-accelerometer experiment from the X post
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import logging
import os
import sys
import time

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib  # type: ignore


CONFIG_PATHS = ["config.toml", os.path.expanduser("~/.config/temple-voice/config.toml")]


def load_config(path: str | None) -> dict:
    for p in ([path] if path else CONFIG_PATHS):
        if p and os.path.exists(p):
            with open(p, "rb") as f:
                c = tomllib.load(f)
            c["_path"] = p
            return c
    if path:
        raise SystemExit(f"config not found: {path}")
    return {}


def _engine(cfg, args):
    from .stt import make_engine
    if getattr(args, "engine", None):
        cfg.setdefault("stt", {})["engine"] = args.engine
    if getattr(args, "model", None):
        k = "model_dir" if cfg["stt"].get("engine") == "sherpa" else "model"
        cfg["stt"][k] = args.model
    print("loading speech model ...", end=" ", flush=True)
    e = make_engine(cfg)
    print(f"{e.name} ready ({e.load_s:.1f}s)")
    return e


def _source(cfg, args):
    from .sources import make_source
    kind = args.source or cfg.get("source", "mic")
    if kind in ("wav", "sim") and not args.file:
        raise SystemExit(f"--source {kind} needs --file path.wav")
    return kind, make_source(kind, cfg, path=args.file, realtime=args.realtime)


def cmd_doctor(cfg, args):
    ok = True
    print(f"python {sys.version.split()[0]} on {sys.platform}; config: {cfg.get('_path', '(defaults)')}")
    for mod, why in [("numpy", "core"), ("scipy", "core"), ("soundfile", "core"), ("httpx", "core"), ("bleak", "Temple over Bluetooth"),
                     ("sounddevice", "microphone source"), ("faster_whisper", "stt engine 'whisper'"), ("sherpa_onnx", "stt engine 'sherpa'"),
                     ("macimu", "MacBook accelerometer demo")]:
        try:
            importlib.import_module(mod)
            print(f"  ok       {mod:15} {why}")
        except Exception as e:  # noqa: BLE001
            print(f"  missing  {mod:15} {why}  ({e.__class__.__name__})")
            ok = ok and mod not in ("numpy", "scipy", "soundfile", "httpx")
    if sys.platform == "darwin":
        try:
            from macimu import IMU
            print(f"  MacBook accelerometer present: {IMU.available()}")
        except Exception:  # noqa: BLE001
            pass
    from .rocketizer import Rocketizer
    r = cfg.get("rocketizer", {})
    good, msg = Rocketizer(r.get("base", "http://127.0.0.1:4820"), r.get("user_id", "nikhil"), webhook=r.get("webhook")).health()
    print(f"  {'ok     ' if good else 'DOWN   '}  rocketizer      {msg}")
    t = cfg.get("temple", {})
    print(f"  temple: characteristics={t.get('characteristics') or 'NOT SET (run sniff + guess)'}  decoder={t.get('decoder', {})}")
    return 0 if ok else 1


def cmd_scan(cfg, args):
    from . import ble_tools
    asyncio.run(ble_tools.scan(args.seconds, args.filter))


def cmd_explore(cfg, args):
    from . import ble_tools
    asyncio.run(ble_tools.explore(args.target))


def cmd_sniff(cfg, args):
    from . import ble_tools
    writes = cfg.get("temple", {}).get("enable_writes")
    asyncio.run(ble_tools.sniff(args.target, args.silent, args.talk, args.out, writes))


def cmd_guess(cfg, args):
    from . import ble_tools
    eng = _engine(cfg, args) if args.transcribe else None
    ble_tools.guess(args.dump, args.char, top=args.top, engine=eng)


def cmd_simdump(cfg, args):
    from . import ble_tools
    print(ble_tools.simulate_dump(args.file, args.out, accel_sr=args.rate))


def _printer(e):
    ts = time.strftime("%H:%M:%S")
    lag = f"  ({e.lag:.1f}s)" if e.lag else ""
    if e.kind == "heard":
        print(f"{ts}  ... {e.text}{lag}")
    elif e.kind == "command":
        print(f"{ts}  >>> [{e.intent}] {e.text}{lag}")
    elif e.kind == "answer":
        print(f"{ts}  <<< {e.text}{lag}\n")
    else:
        print(f"{ts}  ({e.text})")


def cmd_listen(cfg, args):
    from .vad import EnergyVAD
    eng = _engine(cfg, args)
    kind, src = _source(cfg, args)
    vad = EnergyVAD(**cfg.get("vad", {}))
    from .vocab import Corrector
    fix = Corrector(cfg.get("corrections", {}))
    print(f"listening on {kind} (Ctrl+C to stop)\n")

    async def go():
        loop = asyncio.get_running_loop()
        async for ch in src:
            for u in vad.push(ch):
                t = await loop.run_in_executor(None, eng.transcribe, u.audio)
                print(f"[{u.start:6.1f}s] {fix(t)}")
        for u in vad.flush():
            print(f"[{u.start:6.1f}s] {fix(eng.transcribe(u.audio))}")
    try:
        asyncio.run(go())
    except KeyboardInterrupt:
        pass


def cmd_run(cfg, args):
    from .app import Loop
    from .recorder import Recorder
    from .rocketizer import Rocketizer
    r = cfg.get("rocketizer", {})
    rocket = Rocketizer(args.rocketizer or r.get("base", "http://127.0.0.1:4820"), args.user or r.get("user_id", "nikhil"),
                        r.get("scope", "company"), webhook=r.get("webhook"))
    good, msg = rocket.health()
    print(f"rocketizer: {msg}" + ("" if good else "  (commands will fail until it is running)"))
    eng = _engine(cfg, args)
    kind, src = _source(cfg, args)
    rec = Recorder(cfg.get("sessions_dir", "sessions"), cfg.get("record_all", True))
    speak = cfg.get("speak", False) if args.speak is None else args.speak
    loop = Loop(eng, rocket, rec, wake=cfg.get("wake") or ["rocketizer", "hey rocketizer", "ok rocketizer", "hey rocket"],
                speak=speak, vad_kw=cfg.get("vad", {}), out=_printer, corrections=cfg.get("corrections", {}))
    print(f"source: {kind}   session: {rec.dir}\nSay \"Rocketizer, <question>\". Also: \"Rocketizer, start recording <title>\", "
          f"\"... stop recording\", \"... summarise the recording\", \"... remember <note>\". Ctrl+C to stop.\n")
    try:
        asyncio.run(loop.run(src))
    except KeyboardInterrupt:
        pass
    finally:
        rec.close()
        print(f"\nsaved session to {rec.dir}")


def cmd_vanamali(cfg, args):
    from . import vanamali
    eng = _engine(cfg, args) if not args.no_stt else None
    vanamali.run(args.text, args.factor, eng)


def main(argv=None):
    p = argparse.ArgumentParser(prog="temple-voice", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-c", "--config")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    s = sub.add_parser("scan"); s.add_argument("--seconds", type=float, default=10); s.add_argument("--filter", default="")
    s = sub.add_parser("explore"); s.add_argument("target")
    s = sub.add_parser("sniff"); s.add_argument("target"); s.add_argument("--silent", type=float, default=6); s.add_argument("--talk", type=float, default=8); s.add_argument("--out")
    s = sub.add_parser("guess"); s.add_argument("dump"); s.add_argument("--char"); s.add_argument("--top", type=int, default=5)
    s.add_argument("--transcribe", action="store_true"); s.add_argument("--engine"); s.add_argument("--model")
    s = sub.add_parser("sim-dump", help="make a fake sniff dump from a WAV (testing)"); s.add_argument("file"); s.add_argument("--out", default="dumps/sim.jsonl"); s.add_argument("--rate", type=int, default=8000)
    for name in ("listen", "run"):
        s = sub.add_parser(name)
        s.add_argument("--source", choices=["temple", "mic", "macaccel", "wav", "sim"])
        s.add_argument("--file"); s.add_argument("--realtime", action="store_true")
        s.add_argument("--engine", choices=["whisper", "sherpa"]); s.add_argument("--model")
        if name == "run":
            s.add_argument("--rocketizer"); s.add_argument("--user")
            s.add_argument("--speak", action=argparse.BooleanOptionalAction, default=None)
    s = sub.add_parser("vanamali-demo"); s.add_argument("text"); s.add_argument("--factor", type=int, default=40)
    s.add_argument("--no-stt", action="store_true"); s.add_argument("--engine"); s.add_argument("--model")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(message)s")
    cfg = load_config(a.config)
    cfg.setdefault("stt", {})
    fn = {"doctor": cmd_doctor, "scan": cmd_scan, "explore": cmd_explore, "sniff": cmd_sniff, "guess": cmd_guess, "sim-dump": cmd_simdump,
          "listen": cmd_listen, "run": cmd_run, "vanamali-demo": cmd_vanamali}[a.cmd]
    return fn(cfg, a) or 0


if __name__ == "__main__":
    sys.exit(main())
