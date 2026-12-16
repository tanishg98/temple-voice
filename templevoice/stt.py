"""Speech-to-text engines. All local; nothing leaves the laptop.

  whisper   faster-whisper (CTranslate2). Best accuracy, recommended on the Mac.
            Models download from Hugging Face on first use (small.en ~ 480 MB).
  sherpa    sherpa-onnx running Whisper ONNX models from GitHub releases. Lighter,
            no Hugging Face needed. `scripts/get_models.sh` fetches them.
"""
from __future__ import annotations

import glob
import os
import time

import numpy as np

from .dsp import TARGET_SR

# words the decoder should expect; helps Whisper spell the wake word and logistics terms
VOCAB = ("Rocketizer, Shiprocket, NDR, RTO, COD, AWB, pincode, courier, Delhivery, Bluedart, Xpressbees, "
         "Ekart, Shadowfax, SKU, weight discrepancy, remittance.")


class Engine:
    name = "base"

    def transcribe(self, audio: np.ndarray) -> str:  # 16 kHz mono float32
        raise NotImplementedError


class FasterWhisper(Engine):
    name = "whisper"

    def __init__(self, model: str = "small.en", device: str = "auto", compute_type: str = "int8", prompt: str = VOCAB,
                 language: str | None = "en"):
        from faster_whisper import WhisperModel
        self.m = WhisperModel(model, device=device, compute_type=compute_type)
        self.prompt = prompt
        self.language = None if language in (None, "", "auto") else language

    def transcribe(self, audio):
        segs, _ = self.m.transcribe(audio, language=self.language, beam_size=1, vad_filter=False, initial_prompt=self.prompt,
                                    condition_on_previous_text=False, without_timestamps=True)
        return " ".join(s.text.strip() for s in segs).strip()


class SherpaWhisper(Engine):
    name = "sherpa"

    def __init__(self, model_dir: str, threads: int = 2, language: str = "en"):
        import sherpa_onnx
        def pick(pat):
            c = sorted(glob.glob(os.path.join(model_dir, pat)))
            q = [p for p in c if ".int8." in p]
            return (q or c)[0]
        self.r = sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=pick("*encoder*.onnx"), decoder=pick("*decoder*.onnx"), tokens=pick("*tokens.txt"),
            language="" if ".en" in os.path.basename(model_dir.rstrip("/")) or language in (None, "auto") else language,
            task="transcribe", num_threads=threads)

    def transcribe(self, audio):
        s = self.r.create_stream()
        s.accept_waveform(TARGET_SR, np.asarray(audio, np.float32))
        self.r.decode_stream(s)
        return s.result.text.strip()


def make_engine(cfg: dict) -> Engine:
    c = cfg.get("stt", {})
    kind = c.get("engine", "whisper")
    t = time.time()
    if kind == "whisper":
        e = FasterWhisper(c.get("model", "small.en"), c.get("device", "auto"), c.get("compute_type", "int8"), language=c.get("language", "en"))
    elif kind == "sherpa":
        e = SherpaWhisper(c.get("model_dir", "models/sherpa-onnx-whisper-base.en"), c.get("threads", 2), c.get("language", "en"))
    else:
        raise SystemExit(f"unknown stt engine {kind!r} (whisper, sherpa)")
    e.load_s = time.time() - t
    return e
