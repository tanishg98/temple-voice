"""Evaluate the whole speech path: model x input condition -> WER, wake word, intent, speed.

    python evals/run_evals.py                       # default matrix, writes evals/RESULTS.md
    python evals/run_evals.py --quick               # 1 voice, fewer conditions (a few minutes)
    python evals/run_evals.py --models base.en small.en --conditions mic temple_8k

Test speech comes from local Piper voices (three accents) via `piper` (pip install piper-tts);
models are sherpa-onnx Whisper exports from GitHub releases (scripts/get_models.sh --all).
Nothing here needs a network once the models are on disk.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import os
import subprocess
import sys
import time
from collections import defaultdict
from glob import glob

import numpy as np
import soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from templevoice.commands import parse  # noqa: E402
from templevoice.dsp import TARGET_SR, resample  # noqa: E402
from templevoice.sources import sim_source  # noqa: E402
from templevoice.vocab import Corrector  # noqa: E402

MODELS = os.path.join(ROOT, "models")
AUDIO = os.path.join(ROOT, "evals", "audio")

# (text, expected intent or None for "must not trigger")
SET = [
    ("Rocketizer, how many shipments are stuck in Patna today?", "ask"),
    ("Rocketizer, what is our RTO rate this week?", "ask"),
    ("Rocketizer, which courier has the most NDR cases in Bihar?", "ask"),
    ("Rocketizer, show me COD remittance pending for this month.", "ask"),
    ("Rocketizer, why did weight discrepancy charges go up?", "ask"),
    ("Rocketizer, compare Delhivery and Xpressbees delivery times in Mumbai.", "ask"),
    ("Rocketizer, how many orders did we ship yesterday?", "ask"),
    ("Hey Rocketizer, what is the status of AWB one two three four five?", "ask"),
    ("Okay Rocketizer, which pincodes have the highest return rate?", "ask"),
    ("Rocketizer, start recording weekly courier review.", "start_recording"),
    ("Rocketizer, record this meeting called pricing sync.", "start_recording"),
    ("Rocketizer, stop recording.", "stop_recording"),
    ("Rocketizer, summarise the recording.", "summarize"),
    ("Rocketizer, remember that Bluedart has a strike on Friday.", "remember"),
    ("Rocketizer, note that the Ekart pickup moves to four pm.", "remember"),
    ("Rocketizer, repeat that.", "repeat"),
    ("Rocketizer, cancel.", "cancel"),
    ("Rocketizer.", "wake_only"),
    ("I think we should move the review to Thursday.", None),
    ("Shiprocket had a good quarter and the team grew.", None),
    ("The rocket launch was delayed because of the weather.", None),
    ("Delhivery missed the pickup cutoff three times this week.", None),
    ("Sameer will call the courier manager tomorrow morning.", None),
    ("Can you send me the deck before the meeting?", None),
    ("Let us look at the numbers for the north region first.", None),
]
VOICES = {"us-lessac": "vits-piper-en_US-lessac-medium", "us-ryan": "vits-piper-en_US-ryan-medium", "gb-alan": "vits-piper-en_GB-alan-medium"}

# name -> how the 16 kHz input for the recogniser is produced from the clean WAV
CONDITIONS = {
    "mic": dict(kind="mic"),
    "mic_noisy_10dB": dict(kind="mic", snr=10),
    "temple_16k": dict(kind="sim", rate=16000),
    "temple_8k": dict(kind="sim", rate=8000),
    "temple_4k": dict(kind="sim", rate=4000),
    "temple_3k2": dict(kind="sim", rate=3200),
    "temple_8k_weak_12dB": dict(kind="sim", rate=8000, snr=12),
    "temple_8k_5pct_loss": dict(kind="sim", rate=8000, drop=0.05),
    "temple_8k_5pct_loss_no_fill": dict(kind="sim", rate=8000, drop=0.05, conceal=False),
}
ALL_MODELS = ["tiny.en", "base.en", "small.en", "distil-small.en", "base", "small"]


# ------------------------------------------------------------------ text metrics
NUM = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
SAME = {"summarize": "summarise", "cut off": "cutoff", "pick up": "pickup", "blue dart": "bluedart", "pin codes": "pincodes",
        "pin code": "pincode", "okay": "ok", "p m": "pm"}


def norm(s: str) -> list[str]:
    """Score words, not formatting: '4pm' = 'four pm', 'AWB-12345' = 'AWB one two three four five'."""
    s = s.lower()
    s = "".join(c if c.isalnum() else " " for c in s)
    s = re.sub(r"(\d)", r" \1 ", s)                       # 12345 -> 1 2 3 4 5, 4pm -> 4 pm
    s = " ".join(NUM.get(w, w) for w in s.split())
    for a, b in SAME.items():
        s = re.sub(rf"\b{a}\b", b, s)
    return s.split()


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[len(h)], len(r)


# ------------------------------------------------------------------ audio
def synth():
    os.makedirs(AUDIO, exist_ok=True)
    out = []
    for vname, vdir in VOICES.items():
        model = glob(os.path.join(MODELS, vdir, "*.onnx"))
        if not model:
            print(f"  (voice {vname} not downloaded, skipping)")
            continue
        for i, (text, intent) in enumerate(SET):
            p = os.path.join(AUDIO, f"{vname}_{i:02d}.wav")
            if not os.path.exists(p):
                subprocess.run([sys.executable, "-m", "piper", "-m", model[0], "-f", p], input=text.encode(), check=True, capture_output=True)
            out.append((vname, i, text, intent, p))
    return out


def make_input(path: str, cond: dict, seed: int, babble: list[np.ndarray]) -> np.ndarray:
    x, sr = sf.read(path, dtype="float32")
    if cond["kind"] == "mic":
        y = resample(x, sr)
        pad = np.zeros(TARGET_SR // 2, np.float32)
        y = np.concatenate([pad, y, pad])
        if cond.get("snr"):
            rng = np.random.default_rng(seed)
            b = babble[seed % len(babble)]
            b = np.resize(b, len(y)) * 0.6 + rng.normal(scale=0.4 * np.std(b), size=len(y)).astype(np.float32)  # chatter + fan noise
            gain = np.sqrt(np.mean(y ** 2) / (np.mean(b ** 2) + 1e-12) / 10 ** (cond["snr"] / 10))
            y = (y + gain * b).astype(np.float32)
        return y

    async def go():
        return np.concatenate([c async for c in sim_source(path, accel_sr=cond["rate"], drop_rate=cond.get("drop", 0.0),
                                                           snr_db=cond.get("snr", 25.0), conceal=cond.get("conceal", True), seed=seed)])
    return asyncio.run(go())


# ------------------------------------------------------------------ run
def evaluate(models, conds, items, threads, done=None, on_row=None):
    done = done or {}
    from templevoice.stt import SherpaWhisper
    babble = [resample(*sf.read(p, dtype="float32")) for (_, i, _, intent, p) in items if intent is None][:6]   # other people talking
    inputs = {}
    todo = [(m, c) for m in models for c in conds if (m, c) not in done]
    for cname in sorted({c for _, c in todo}):
        for k, (v, i, text, intent, p) in enumerate(items):
            inputs[(cname, k)] = make_input(p, CONDITIONS[cname], seed=k, babble=babble)
    rows = list(done.values())
    for m in models:
        if not any(mm == m for mm, _ in todo):
            continue
        mdir = os.path.join(MODELS, f"sherpa-onnx-whisper-{m}")
        if not os.path.isdir(mdir):
            print(f"  (model {m} not downloaded, skipping)")
            continue
        eng = SherpaWhisper(mdir, threads=threads, language="en")
        fix = Corrector()
        for cname in conds:
            if (m, cname) in done:
                continue
            errs = words = errs_fixed = 0
            wake_hit = wake_n = false_wake = neg_n = intent_ok = cmd_n = 0
            ms, audio_s, misses, hyps = [], 0.0, [], []
            for k, (v, i, text, intent, p) in enumerate(items):
                a = inputs[(cname, k)]
                t0 = time.perf_counter()
                raw = eng.transcribe(a)
                ms.append((time.perf_counter() - t0) * 1000)
                audio_s += len(a) / TARGET_SR
                hyp = fix(raw)                     # what the app actually uses
                hyps.append({"voice": v, "i": i, "ref": text, "raw": raw})
                e, n = wer(text, raw)
                errs += e
                words += n
                errs_fixed += wer(text, hyp)[0]
                c = parse(hyp)
                if intent is None:
                    neg_n += 1
                    if c is not None:
                        false_wake += 1
                        misses.append(f"false wake: {hyp!r}")
                else:
                    cmd_n += 1
                    wake_n += 1
                    wake_hit += c is not None
                    ok = c is not None and c.intent == intent
                    intent_ok += ok
                    if not ok:
                        misses.append(f"{intent} -> {c.intent if c else 'no wake'}: {hyp!r}")
            r = dict(model=m, condition=cname, wer=errs / max(words, 1), wer_fixed=errs_fixed / max(words, 1), wake_recall=wake_hit / max(wake_n, 1),
                     false_wake=false_wake / max(neg_n, 1), intent_acc=intent_ok / max(cmd_n, 1),
                     ms_median=float(np.median(ms)), rtf=sum(ms) / 1000 / audio_s, n=len(items), misses=misses, hyps=hyps)
            rows.append(r)
            if on_row:
                on_row(r)
            print(f"  {m:16} {cname:28} WER {r['wer']:6.1%} -> {r['wer_fixed']:6.1%}  wake {r['wake_recall']:6.1%}  false {r['false_wake']:5.1%}  "
                  f"intent {r['intent_acc']:6.1%}  {r['ms_median']:5.0f} ms  RTF {r['rtf']:.2f}", flush=True)
    return rows


def report(rows, path, meta):
    by_cond = defaultdict(list)
    for r in rows:
        by_cond[r["condition"]].append(r)
    L = ["# Evaluation results", "", meta, "",
         "WER = word error rate on the full sentence, straight from Whisper (lower is better); WER fixed = after the logistics word fix-ups in templevoice/vocab.py, which is what the app uses. Wake = commands whose wake word was found. "
         "False wake = ordinary sentences that triggered a command (must be 0). Intent = commands understood as the right action. "
         "ms = median time to transcribe one utterance on this machine; RTF = compute time / audio time.", ""]
    L += ["| model | condition | WER | WER fixed | wake | false wake | intent | ms | RTF |", "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        L.append(f"| {r['model']} | {r['condition']} | {r['wer']:.1%} | {r['wer_fixed']:.1%} | {r['wake_recall']:.0%} | {r['false_wake']:.0%} | "
                 f"{r['intent_acc']:.0%} | {r['ms_median']:.0f} | {r['rtf']:.2f} |")
    L += ["", "## Misses (first 6 per row)", ""]
    for r in rows:
        if r["misses"]:
            L.append(f"**{r['model']} / {r['condition']}**")
            L += [f"- {m}" for m in r["misses"][:6]]
            L.append("")
    open(path, "w").write("\n".join(L) + "\n")
    json.dump(rows, open(path.replace(".md", ".json"), "w"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="*")
    ap.add_argument("--conditions", nargs="*")
    ap.add_argument("--voices", nargs="*")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--resume", action="store_true", help="skip model/condition pairs already in RESULTS.partial.jsonl")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", default=os.path.join(ROOT, "evals", "RESULTS.md"))
    a = ap.parse_args()
    items = synth()
    if a.voices or a.quick:
        keep = a.voices or ["us-lessac"]
        items = [x for x in items if x[0] in keep]
    models = a.models or (["base.en", "small.en"] if a.quick else ALL_MODELS)
    conds = a.conditions or (["mic", "temple_8k", "temple_4k"] if a.quick else list(CONDITIONS))
    print(f"{len(items)} utterances x {len(models)} models x {len(conds)} conditions", flush=True)
    import platform
    partial = a.out.replace(".md", ".partial.jsonl")
    done = {}
    if a.resume and os.path.exists(partial):
        for line in open(partial):
            r = json.loads(line)
            done[(r["model"], r["condition"])] = r
        print(f"resuming: {len(done)} rows already done")

    def save(r):
        with open(partial, "a") as f:
            f.write(json.dumps(r) + "\n")
    rows = evaluate(models, conds, items, a.threads, done, save)
    order = {(m, c): i for i, (m, c) in enumerate((m, c) for m in models for c in conds)}
    rows = sorted((r for r in rows if (r["model"], r["condition"]) in order), key=lambda r: order[(r["model"], r["condition"])])
    meta = (f"{len(items)} utterances ({len({x[0] for x in items})} synthetic voices: {', '.join(sorted({x[0] for x in items}))}), "
            f"{sum(1 for x in items if x[3] is None)} of them ordinary sentences that must not trigger. "
            f"Machine: {platform.machine()} {platform.system()}, {os.cpu_count()} CPUs, sherpa-onnx int8, {a.threads} threads.")
    report(rows, a.out, meta)
    print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
