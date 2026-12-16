---
name: temple-setup
description: Set up temple-voice on this Mac end to end - install, test with the mic, connect the Temple wearable over Bluetooth (scan, sniff, guess the packet layout), wire it to Rocketizer, and verify a spoken command works. Use when the user says "set up temple voice", "connect my Temple", or runs /temple-setup.
argument-hint: "[mic-only | temple | check]"
---

# Set up temple-voice on this Mac

You are setting up https://github.com/tanishg98/temple-voice for the person at this Mac. They own a Temple
wearable and want to talk to Rocketizer (their local workspace app on http://127.0.0.1:4820) through it.
Read `README.md` and `docs/REVERSE_ENGINEERING.md` in the repo before starting; they are the source of truth.

Work through the phases in order. After each phase, tell the person in one line what passed. Stop and ask
only when you need them to do something physical (talk, stay silent, put the Temple on, close the phone app)
or to approve an install. `$ARGUMENTS` can be `mic-only` (stop after phase 3), `temple` (skip to phase 4 if
1-3 already pass), or `check` (run `temple-voice doctor` and the phase 3 self-test only).

## Phase 1: machine and repo

1. Confirm macOS on Apple Silicon (`uname -m` is `arm64`) and macOS 14 or newer (`sw_vers`).
2. Find the repo: if the current folder has `templevoice/`, use it. Otherwise clone
   `https://github.com/tanishg98/temple-voice` into `~/code/temple-voice` (ask first if that folder exists).
3. Make sure `uv` exists (`which uv`); if not, ask to run `brew install uv` (or the official installer if no brew).
4. `uv venv && source .venv/bin/activate && uv pip install -e ".[all,macaccel,dev]"`
5. `cp -n config.example.toml config.toml`
6. Run `temple-voice doctor` and read it. `numpy scipy soundfile httpx bleak sounddevice faster_whisper` must be ok.

## Phase 2: Rocketizer

1. `curl -s localhost:4820/api/ws/users | head -c 300`. If it answers, note which user ids exist and set
   `[rocketizer] user_id` in config.toml to the person's own id (ask which one is them if unclear).
2. If nothing answers: ask the person where their Rocketizer server lives and how they start it.
   Start it in the background from that folder: `uv run --with fastapi --with uvicorn python server.py`, wait ~10 s, retry the curl.
   Never use the broad `pkill` in its run.sh.
3. If there is no Rocketizer on this Mac, start the stand-in so everything else can be tested:
   `python tests/fake_rocketizer.py 4820 &` and tell the person answers will be placeholders.

## Phase 3: self-test without speaking (proves the pipeline)

1. Make test speech with the Mac's own voice:
   ```bash
   say -o /tmp/tv_ask.aiff "Rocketizer, how many shipments are stuck in Patna today?"
   afconvert -f WAVE -d LEI16@16000 /tmp/tv_ask.aiff /tmp/tv_ask.wav
   ```
2. `temple-voice run --source wav --file /tmp/tv_ask.wav --no-speak` must print a `>>> [ask]` line and a `<<<` answer.
   The first run downloads the Whisper model (small.en, ~480 MB): say so, it takes a minute.
3. Same file through the simulated Temple: `temple-voice run --source sim --file /tmp/tv_ask.wav --no-speak`.
4. Live mic: `temple-voice run --source mic` in the background, ask the person to say
   "Rocketizer, what is our RTO rate this week?", check the output, then stop that process (only the one you started).
   macOS will ask for **Microphone** access for the terminal app. With computer use on, you may click Allow;
   otherwise ask the person to.

## Phase 4: connect the Temple (needs the person and the device)

Bluetooth permission: the terminal app (Terminal, iTerm, or Claude) needs **System Settings → Privacy & Security → Bluetooth**.
If `temple-voice scan` finds nothing or errors about authorization, open that pane (computer use: open System Settings,
go to Privacy & Security → Bluetooth, switch the terminal app on) and run it again. Ask before changing any other setting.

1. Ask the person to wear the Temple, switch it on, and **close the Temple app on their phone** (or turn phone Bluetooth off):
   BLE devices accept one connection.
2. `temple-voice scan` → find the entry flagged `<== Temple?` (or ask which name it is).
3. `temple-voice explore "<name>"` → read the service list. Note notify characteristics and any writable control points.
4. `temple-voice sniff "<name>"` → tell the person exactly when: stay **silent and still** when it says SILENT, then
   **talk continuously** (count one to thirty) when it says TALK. Read the ranking table it prints.
   - No high-rate characteristic at all: the device needs an "enable streaming" write. Follow
     docs/REVERSE_ENGINEERING.md step 4 (iPhone PacketLogger or Android HCI snoop), help the person capture it, put the
     write in `[temple] enable_writes`, and sniff again. Never write guessed bytes to unknown characteristics and never
     touch firmware-update (DFU) services.
5. `temple-voice guess dumps/sniff-*.jsonl --transcribe` (newest dump). Play the top WAVs with `afplay` and judge
   which sounds like speech; the transcript line under each guess helps. Put the printed `[temple]` block for the best
   one into config.toml (merge with the existing `[temple]` section, keep `name`).
6. `temple-voice listen --source temple`: ask the person to say a few sentences; check the transcript.
   If it is poor: re-sniff with `--talk 20` to measure the rate better, try the next guess, or raise `[vad] start_db`.
7. Set `source = "temple"` in config.toml.

## Phase 5: done

1. `temple-voice run` and have the person try: a question, "Rocketizer, start recording test", a sentence,
   "Rocketizer, stop recording", "Rocketizer, summarise the recording".
2. Show them the session folder it printed (`sessions/<date>/README.md`, `recordings/`).
3. Offer (do not do unasked) to make it start at login with a LaunchAgent that runs `temple-voice run` from the repo.
4. Summarise: what works, the measured sample rate and layout, anything still open.

## Rules

- Everything stays on this Mac. Do not upload audio, transcripts or sniff dumps anywhere.
- Stop only processes you started, by PID.
- Do not edit the person's shell profile or system settings beyond the Bluetooth and Microphone permissions above without asking.
