"""Synthesize test utterances with a local Piper voice, for tests/ without a human.

    python scripts/make_fixtures.py models/vits-piper-en_US-lessac-medium tests/fixtures
"""
import os
import sys

import numpy as np
import soundfile as sf

PHRASES = {
    "ask": "Rocketizer, how many shipments are stuck in Patna today?",
    "chatter": "I think we should move the review to Thursday.",
    "startrec": "Rocketizer, start recording weekly courier review.",
    "note1": "Delhivery missed the pickup cutoff three times this week.",
    "note2": "Action item: Sameer will call the courier manager tomorrow.",
    "stoprec": "Rocketizer, stop recording.",
    "summary": "Rocketizer, summarise the recording.",
    "remember": "Rocketizer, remember that Bluedart has a strike on Friday.",
    "wake": "Rocketizer.",
    "followup": "What is our RTO rate this week?",
}


def main(model_dir, out):
    """Uses the `piper` CLI (pip install piper-tts) with a Piper voice from sherpa-onnx's GitHub releases."""
    import glob
    import subprocess
    model = glob.glob(os.path.join(model_dir, "*.onnx"))[0]
    os.makedirs(out, exist_ok=True)
    for k, text in PHRASES.items():
        path = os.path.join(out, k + ".wav")
        subprocess.run([sys.executable, "-m", "piper", "-m", model, "-f", path], input=text.encode(), check=True, capture_output=True)
        x, sr = sf.read(path, dtype="float32")
        print(k, f"{len(x) / sr:.1f}s", text)
    # one continuous "meeting" with pauses between utterances, for the end-to-end test
    seq = ["chatter", "ask", "startrec", "note1", "note2", "stoprec", "summary", "remember", "wake", "followup"]
    parts = []
    for k in seq:
        x, sr = sf.read(os.path.join(out, k + ".wav"), dtype="float32")
        parts += [np.zeros(int(sr * 1.5), np.float32), x]
    parts.append(np.zeros(int(sr * 1.5), np.float32))
    sf.write(os.path.join(out, "session.wav"), np.concatenate(parts), sr)
    print("session.wav", " -> ".join(seq))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
