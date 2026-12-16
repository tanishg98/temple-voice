# temple-voice

Talk to **Rocketizer** through your **Temple**. The wearable's skull-vibration sensors stream to your Mac over Bluetooth. The Mac turns that vibration back into speech, transcribes it locally with Whisper, and anything that starts with **"Rocketizer, ..."** becomes a command. Everything you say is kept as a session recording, so each command carries its own audio.

Until the Temple is connected, the same pipeline runs on AirPods or the laptop mic.

- [Fastest path: let Claude set it up](#fastest-path-let-claude-set-it-up)
- [What you can say](#what-you-can-say)
- [How it works](#how-it-works)
- [Manual setup](#manual-setup)
- [Connecting the Temple](#connecting-the-temple)
- [Configuration](#configuration)
- [Evals: how well it works](#evals-how-well-it-works)
- [Tests](#tests)
- [Troubleshooting](#troubleshooting)
- [Background](#background-the-x-post)
- [Files](#files)

---

## Fastest path: let Claude set it up

This repo ships a Claude Code skill, **`/temple-setup`**, that does the whole setup on your Mac. It installs everything and checks that Rocketizer is up. Then it runs a self-test using the Mac's own voice, tries your mic, and walks you through connecting the Temple: scan, sniff, guess the packet layout, write the config, and a live test. It only stops when it needs you to talk, stay quiet, put the Temple on, or approve an install.

**1. Install the skill** (once, so it works in any folder):

```bash
git clone https://github.com/tanishg98/temple-voice ~/code/temple-voice
mkdir -p ~/.claude/skills && cp -r ~/code/temple-voice/.claude/skills/temple-setup ~/.claude/skills/
```

If you open Claude Code inside the repo folder, the skill is picked up automatically, and so is `CLAUDE.md`.

**2. Turn on computer use** (optional, but it lets Claude click through the macOS permission screens for Bluetooth and Microphone instead of asking you to):

- **Claude Code in the terminal** (macOS 14+, a Pro/Max plan): run `/mcp`, select **computer-use**, choose **Enable**. Grant **Accessibility** and **Screen Recording** when macOS asks, then restart Claude Code if prompted. Docs: https://code.claude.com/docs/en/computer-use
- **Claude desktop app:** Settings → turn on letting Claude use your computer. Docs: https://code.claude.com/docs/en/desktop

Computer use asks before each app it controls, and you can press Esc to stop it.

**3. Run it:**

```bash
cd ~/code/temple-voice && claude
```

then type:

```
/temple-setup
```

Use `/temple-setup mic-only` to stop once the mic works, `/temple-setup temple` to go straight to connecting the Temple, or `/temple-setup check` for a health check.

**Or paste this into Claude** if you'd rather not install the skill:

> Clone https://github.com/tanishg98/temple-voice to ~/code/temple-voice, read its README.md, CLAUDE.md and .claude/skills/temple-setup/SKILL.md, then follow that skill step by step on this Mac. Use computer use for the macOS Bluetooth and Microphone permission screens. Tell me when you need me to talk, stay silent, or put the Temple on.

---

## What you can say

| Say | What happens |
|---|---|
| "Rocketizer, how many shipments are stuck in Patna today?" | Sent to Rocketizer. The answer is printed, spoken (macOS `say`) and logged with the audio clip. |
| "Rocketizer." *(pause)* "What is our RTO this week?" | A bare wake word arms it for 8 seconds, and the next sentence is the command. |
| "Rocketizer, start recording weekly courier review" | Everything said until "stop" is saved as `recordings/<time>-weekly-courier-review.md` plus `.wav`. |
| "Rocketizer, stop recording" | Closes the recording. |
| "Rocketizer, summarise the recording" | Sends the last recording's transcript to Rocketizer for a summary with action items. |
| "Rocketizer, remember that Bluedart has a strike on Friday" | Saved to your Rocketizer memory. |
| "Rocketizer, repeat that" / "Rocketizer, cancel" | Repeats the last answer / does nothing. |
| anything else | Only transcribed into the session log. |

**Hinglish works too:** "Rocketizer, recording shuru karo", "... recording band karo", "... yaad rakhna ki ...". For mixed Hindi and English speech, use a multilingual model (see [Configuration](#configuration)).

**Wake word:** Whisper mishears "Rocketizer" in many ways ("rocket timer", "Rokitizer", "Rocketheimer"), so it's matched fuzzily and then corrected. Ordinary sentences such as "Shiprocket had a good quarter" or "the rocket launch was delayed" don't trigger it: the evals measure 0% false wakes.

**Everything is recorded** in `sessions/<date_time>/`:

```
session.wav            the whole stream (16 kHz)
README.md              readable log: what was said, each command, each answer
transcript.jsonl       every utterance with time and the command it triggered
commands.jsonl         every command, Rocketizer's answer, and a link to its audio clip
clips/0007.wav         audio of each utterance
recordings/<title>.md  "start recording ..." blocks with timestamped lines, plus their .wav
```

---

## How it works

```
 Temple (2 accelerometers pressed on the temple)
   │  Bluetooth LE notifications: raw vibration samples
   ▼
 decoder          packets → (n × 6) frames; fills lost packets      packets.py
   ▼
 vibration → speech                                                dsp.py
   band-pass 80 Hz..Nyquist · strongest axis per sensor · fuse both sensors
   · treble lift · auto-gain capped at the noise floor · resample to 16 kHz
   ▼
 utterance cutter (energy VAD, adaptive noise floor, 0.6 s pre-roll) vad.py
   ▼
 Whisper on the Mac (faster-whisper or sherpa-onnx)                stt.py
   ▼
 logistics word fix-ups (Delhivery, Xpressbees, pincode, RTO …)    vocab.py
   ▼
 "Rocketizer, …"? ── no ──► transcript only                        commands.py
   │ yes
   ▼
 Rocketizer   POST /api/ws/ask  (channel "voice", last 2 Q&A as history)   rocketizer.py
   ▼
 printed + spoken + logged with the audio clip                     recorder.py, app.py
```

Nothing goes to the cloud. Audio, transcripts and recordings stay in `sessions/` on the Mac, and Rocketizer runs locally on `127.0.0.1:4820`. Audio keeps being recorded while Rocketizer thinks: transcription runs in a worker thread and each command runs as its own task. Signal-processing details and design choices are in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

**Rocketizer side:** asks and memory saves arrive with `channel: "voice"` and show up as **Voice** in Rocketizer's audit log. To send commands somewhere else, set `[rocketizer] webhook`. Every command is then POSTed as `{"kind": "ask"|"remember", "text", "user_id"}`, which works with n8n, a Slack relay, and similar tools.

---

## Manual setup

Requirements: an Apple Silicon Mac, Python 3.10+, [uv](https://docs.astral.sh/uv/) (`brew install uv`).

```bash
git clone https://github.com/tanishg98/temple-voice && cd temple-voice
uv venv && source .venv/bin/activate
uv pip install -e ".[all,macaccel,dev]"
cp config.example.toml config.toml
temple-voice doctor          # shows what's installed and whether Rocketizer answers
```

Start Rocketizer (any server that implements the API below on `127.0.0.1:4820`). Without it, `python tests/fake_rocketizer.py 4820` gives placeholder answers so you can test everything else.

**Self-test without speaking:**

```bash
say -o /tmp/ask.aiff "Rocketizer, how many shipments are stuck in Patna today?"
afconvert -f WAVE -d LEI16@16000 /tmp/ask.aiff /tmp/ask.wav
temple-voice run --source wav --file /tmp/ask.wav --no-speak     # expect a ">>> [ask]" line and an answer
temple-voice run --source sim --file /tmp/ask.wav --no-speak     # same audio through a simulated Temple
```

**Live with the mic or AirPods:**

```bash
temple-voice run --source mic
```

The first run downloads the Whisper `small.en` model (~480 MB). macOS asks once for Microphone access for your terminal app. In each new terminal, run `source .venv/bin/activate` first.

---

## Connecting the Temple

Temple has no public SDK, and its Bluetooth protocol isn't published, so you work it out once on your own device. That takes about 10 minutes. Full guide, including what to do if it won't stream: [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md).

```bash
# 1. close the Temple app on your phone (BLE allows one connection); allow Bluetooth for your terminal app
#    (System Settings → Privacy & Security → Bluetooth)
temple-voice scan                                   # find it
temple-voice explore "Temple"                       # list its services and characteristics
temple-voice sniff "Temple"                         # stay SILENT 6 s, then TALK 8 s; ranks the characteristic carrying voice
temple-voice guess dumps/sniff-*.jsonl --transcribe # finds the byte layout and sample rate, writes WAVs, prints config
# 2. paste the printed [temple] block into config.toml, listen to dumps/guesses/*.wav (afplay) if unsure
temple-voice listen --source temple                 # transcription only, to check quality
temple-voice run --source temple                    # the real thing
```

`guess` tries up to 1,700 byte layouts (header and footer length, int16/int24/int32/float32, byte order, 1–12 channels). It scores each one on how smooth the channels are, and how much the voice band rises when you talk, and prefers the simplest layout among near-ties. On a simulated Temple with a hidden layout it recovers the header, sample type, byte order, channel count and sample rate exactly (tested).

**What matters most is Temple's sample rate.** In the evals, 8 kHz and above is as good as a mic, 4 kHz loses about a fifth of commands, and 3.2 kHz loses most of them. `sniff` measures it.

Try the whole procedure without hardware:

```bash
temple-voice sim-dump tests/fixtures/ask.wav --out dumps/sim.jsonl
temple-voice guess dumps/sim.jsonl --transcribe
```

**Also included:** `sudo .venv/bin/temple-voice vanamali-demo "Rocketizer, how many shipments"` re-runs the X-post experiment on the MacBook's own accelerometer (see [Background](#background-the-x-post)).

---

## Configuration

`config.toml` (start from `config.example.toml`):

```toml
source = "temple"                 # temple | mic | macaccel | wav | sim
speak = true                      # read answers aloud
wake = ["rocketizer", "hey rocketizer", "ok rocketizer", "hey rocket", "रॉकेटाइज़र"]

[rocketizer]
base = "http://127.0.0.1:4820"
user_id = "nikhil"                # whose access Rocketizer answers with
# webhook = "http://127.0.0.1:5678/webhook/voice"

[stt]
engine = "whisper"                # faster-whisper (best on the Mac); "sherpa" needs no Hugging Face
model = "small.en"                # English. For Hinglish use "small" or "medium" with language = "en"
language = "en"                   # "en" writes English even for Hindi speech; "hi" or "auto" for Hindi script

[corrections]                     # extra fix-ups on top of templevoice/vocab.py
"tush are" = "Tushar"

[temple]                          # from `temple-voice guess`
characteristics = ["0000fff1-0000-1000-8000-00805f9b34fb"]
sample_rate = 8000
sensors = 2
[temple.decoder]
header = 2
dtype = "i16"
endian = "little"
channels = 6
```

**Which model?** On the evals below, `small.en` is the most accurate English model and `base.en` is about 3x faster with nearly the same command accuracy. For Hinglish, multilingual `small` with `language = "en"` writes the command in English, which Rocketizer handles well. With Hindi script output, Whisper truncates long sentences on the sherpa engine, so use faster-whisper there.

---

## Evals: how well it works

`python evals/run_evals.py` (about 45 minutes; `--quick` takes about 3) synthesises 75 utterances: 25 sentences × 3 voices (US ×2, British). 21 of them are ordinary sentences that must **not** trigger. It runs them through each Whisper model under 9 input conditions, and writes [evals/RESULTS.md](evals/RESULTS.md).

**Commands understood correctly** (right action, wake word caught), 54 commands per cell:

| input | `tiny.en` | `base.en` | `small.en` | `small` | `distil-small.en` |
|---|---:|---:|---:|---:|---:|
| Mic, quiet room | 98% | 100% | 100% | 100% | 100% |
| Mic, people talking nearby (10 dB) | 78% | 96% | 94% | 93% | 94% |
| Temple at 16 kHz | 93% | 100% | 100% | 96% | 78% |
| Temple at 8 kHz | 96% | 100% | 100% | 100% | 85% |
| Temple at 4 kHz | 72% | 83% | 91% | 96% | 85% |
| Temple at 3.2 kHz | 54% | 67% | 87% | 87% | 83% |
| Temple 8 kHz, loose fit (weak signal) | 72% | 83% | 96% | 91% | 81% |
| Temple 8 kHz, 5% Bluetooth packets lost | 94% | 94% | 98% | 100% | 83% |
| ... same, without loss filling | 93% | 94% | 100% | 100% | 80% |
| *time per sentence here* | 0.2 s | 0.4 s | 1.1 s | 1.4 s | 0.5 s |
| *words wrong (mic, after fix-ups)* | 18% | 9% | 5% | 9% | 10% |

**False wakes: 0** in all 54 model-and-input combinations (21 ordinary sentences each, 1,134 checks), plus 0 of 50 near-miss sentences such as "Docket size is too large", "Rocky tries to fix the pickup" and "Rockets are fun" (`tests/wake_negatives.txt`, part of the test suite).

What this means in practice:

- **Use `small.en`** (the default). It understood 100% of commands on the mic and on Temple at 8 kHz or more, and 94-96% in a noisy room or with a loose fit. If the Mac feels slow, `base.en` is about 3x faster and still 100% at 8 kHz.
- **For Hinglish, use the multilingual `small`** with `language = "en"`. It is close to `small.en` (100% at 8 kHz) and holds up better on a slower sensor (96% vs 91% at 4 kHz).
- **Skip `distil-small.en` and `tiny.en` for the Temple.** Distil is fine on a mic but drops to about 80% on vibration audio.
- **Temple's sample rate decides everything:** 8 kHz or more is as good as a mic. At 4 kHz the recommended models get 83-96%, and at 3.2 kHz 67-87%. `sniff` measures it on the real device.
- **Wear it snugly.** A weak signal costs 4 points with `small.en` and up to 24 with `tiny.en`.
- **Bluetooth losses are not a problem:** with 5% packet loss the recommended models still get 94-100%. Filling the gaps doesn't change accuracy, but it keeps recordings the right length.

Improvements from this round of evals: the first full run showed commands lost to mishearings ("Rocketizer **notes** that ...", "repeat **fat**", "cancel" heard as "Hansel", "Rachitizer", "Rocky Ties") and to a wake-word cut bug. After fixing them, Temple-path accuracy went up 2-10 points per condition (for example small.en, weak signal: 89% → 96%; base.en, 4 kHz: 74% → 83%) with no new false wakes. Full tables, every miss and every transcript: [evals/RESULTS.md](evals/RESULTS.md), [evals/RESULTS.json](evals/RESULTS.json).

Not covered here: real Temple hardware, a real human voice and accent (the voices are synthetic US and British), and faster-whisper, which needs Hugging Face to download its models (blocked in the build container). faster-whisper runs the same Whisper weights plus the logistics vocabulary prompt, so expect equal or better results on the Mac.

Hindi check (synthetic Hindi voice, 3 commands): `.en` models turn Hindi into unrelated English. Multilingual models with `language = "hi"` write Devanagari but cut long sentences short on sherpa. With `language = "en"` they give usable English commands ("Rocketizer, recording, start."), which is why `en` is the recommended setting for Hinglish.

Measured on a 4-core Linux container with no GPU, using sherpa-onnx int8. An Apple Silicon Mac is faster, and faster-whisper with the vocabulary prompt is more accurate on courier names.

---

## Tests

```bash
bash scripts/get_models.sh --with-tts                      # whisper base.en + a Piper voice, from GitHub releases
uv pip install piper-tts
python scripts/make_fixtures.py models/vits-piper-en_US-lessac-medium tests/fixtures
pytest -q
```

The 46 tests cover:

- **Signal path:** the streaming resampler is bit-exact against offline resampling. The packet codec handles every sample type and byte order, counts drops, and fills lost packets. The DSP recovers a tone from two rotated, gravity-loaded sensors. The VAD finds utterances.
- **Understanding:** the wake word and intents (including Hinglish and real mishearings from the evals), no false wakes on a 50-sentence near-miss corpus, and the word fix-ups.
- **Integration:** the Rocketizer client, against a stand-in with the same SSE contract (`tests/fake_rocketizer.py`). `guess` recovers a hidden layout. A 44-second spoken session runs end to end through both the mic path and the simulated Temple.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `scan` finds nothing | Bluetooth permission for the terminal app (System Settings → Privacy & Security → Bluetooth); Temple on and **not** connected to the phone app |
| connected, "no data for 5 s" | the device needs an enable-streaming write: docs/REVERSE_ENGINEERING.md step 4 |
| words garbled on the Temple only | low sample rate: `sniff --talk 20` to measure it; try the next `guess`; see the evals table |
| triggers on chewing or walking | raise `[vad] start_db` (default 9) |
| misses quiet speech | lower `start_db`, or set `hang_ms = 900` if it cuts you off mid-sentence |
| a name is always wrong | add it under `[corrections]` |
| Rocketizer unreachable | start your Rocketizer server; `temple-voice doctor` shows the URL it tried |
| first run is slow | it's downloading the Whisper model (one time) |

---

## Background: the X post

[@whyvanamali](https://x.com/whyvanamali/status/2122276417031585879): *"I reverse engineered @deepigoyal's Temple so my laptop can hear me without a microphone."*

Temple doesn't hear your voice through the air. It picks up speech as vibration through the skull, using two high-rate accelerometers. He showed a laptop can do the same with the hidden motion sensor in Apple Silicon MacBooks ([olvvier/apple-silicon-accelerometer](https://github.com/olvvier/apple-silicon-accelerometer)) plus Whisper. That sensor reports only about 800 times a second, which is too slow for speech, so he played the audio about 40x slower and sped the recording back up. It proves the idea but can't be live. `temple-voice vanamali-demo` reproduces it, and `--source macaccel` streams it live (good as a "someone is speaking" trigger, not for words).

This repo takes the other route: if you have a real Temple, read its sensors directly and make it live.

---

## Files

```
templevoice/
  cli.py          the temple-voice command (doctor, scan, explore, sniff, guess, sim-dump, listen, run, vanamali-demo)
  sources.py      temple (BLE) · mic · macaccel · wav · sim
  packets.py      BLE payload → sample frames (configurable layout, drop counting, loss fill)
  dsp.py          accelerometer → speech; streaming resampler
  vad.py          utterance cutting
  stt.py          faster-whisper / sherpa-onnx, language option
  vocab.py        logistics word fix-ups
  commands.py     wake word + intents (English and Hinglish)
  rocketizer.py   /api/ws/ask (SSE) and /api/ws/memory, or any webhook
  recorder.py     sessions/<date>/ …
  app.py          the live loop
  ble_tools.py    scan / explore / sniff / guess / simulated dumps
  vanamali.py     the MacBook accelerometer experiment
evals/run_evals.py, evals/RESULTS.md     model × condition evaluation
tests/                                  pytest suite + fake Rocketizer
.claude/skills/temple-setup/SKILL.md    the /temple-setup skill
CLAUDE.md                               notes for Claude working in this repo
docs/REVERSE_ENGINEERING.md             connecting a Temple step by step
docs/HOW_IT_WORKS.md                    signal path and design choices
```
