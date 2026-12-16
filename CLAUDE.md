## temple-voice

Temple wearable (or any mic) -> skull-vibration DSP -> local Whisper -> "Rocketizer, ..." voice commands to the
Rocketizer workspace API (http://127.0.0.1:4820), with every session recorded.
Layout and usage: README.md. Temple connection: docs/REVERSE_ENGINEERING.md. Signal path: docs/HOW_IT_WORKS.md.
Setup on a Mac: the `temple-setup` skill (`/temple-setup`).

### Conventions
- Local only: audio, transcripts and sniff dumps never leave the machine.
- Code in `templevoice/`, one concern per module (sources, packets, dsp, vad, stt, vocab, commands, rocketizer, recorder, app, ble_tools).
- Rocketizer contract: POST /api/ws/ask {q, user_id, scope, channel:"voice", history} -> SSE `step`* then `answer`, `done`;
  POST /api/ws/memory {user_id, scope, kind, text, source, channel:"voice"}. Keep `tests/fake_rocketizer.py` in step with it.
- Misheard domain words go in `templevoice/vocab.py` (or `[corrections]` in config.toml), not in the command regexes.

### Checks
- `pytest -q` (audio tests need `bash scripts/get_models.sh --with-tts` + `python scripts/make_fixtures.py ...`).
- `python evals/run_evals.py --quick` after touching dsp/vad/stt/commands/vocab; full run regenerates evals/RESULTS.md.

### Pitfalls
- AccelToAudio: prime the band-pass from the first frame (gravity step) and keep the auto-gain capped by the noise floor,
  or the VAD never sees pauses.
- Smoothing in dsp.py is per sample count, never per chunk: BLE packets are tiny.
- Commands run as concurrent tasks; answers can finish out of order. Tests compare intents in the order heard.
- Temple's BLE protocol is unknown until sniffed on a real device; never write guessed bytes or touch DFU services.
