#!/usr/bin/env bash
# Offline models from GitHub releases (no Hugging Face account or network needed beyond github.com).
#   whisper base.en (sherpa-onnx)  ~ 200 MB   used by `--engine sherpa` and by the tests
#   Piper "lessac" voice           ~  60 MB   only for generating test audio (--with-tts)
#   --all: the voices and Whisper sizes the evals compare (~3.5 GB)
# faster-whisper (the default engine) downloads its own model from Hugging Face on first run instead.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models && cd models
get() { [ -d "$1" ] || { echo "downloading $1"; curl -fSL "$2" | tar xj; }; }
REL=https://github.com/k2-fsa/sherpa-onnx/releases/download
get sherpa-onnx-whisper-base.en "$REL/asr-models/sherpa-onnx-whisper-base.en.tar.bz2"
case "${1:-}" in
  --with-tts|--all) get vits-piper-en_US-lessac-medium "$REL/tts-models/vits-piper-en_US-lessac-medium.tar.bz2" ;;
esac
if [ "${1:-}" = "--all" ]; then   # everything evals/run_evals.py compares (~3.5 GB)
  for v in en_US-ryan-medium en_GB-alan-medium hi_IN-pratham-medium; do get vits-piper-$v "$REL/tts-models/vits-piper-$v.tar.bz2"; done
  for m in tiny.en small.en distil-small.en base small; do get sherpa-onnx-whisper-$m "$REL/asr-models/sherpa-onnx-whisper-$m.tar.bz2"; done
fi
echo "models ready in $(pwd)"
