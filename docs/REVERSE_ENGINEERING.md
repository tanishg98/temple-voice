# Connecting a Temple, step by step

Temple has no public SDK or developer API, and nobody has published its Bluetooth protocol. You can only work it out on a real device. This guide covers that, from easiest to hardest. Every step works on **your own device** and only reads the sensor data it already sends out.

What we know about the hardware (from Deepinder Goyal's public comments on @whyvanamali's post):
* It is worn on the temple and is mainly a health sensor (cerebral blood flow), not a dictation device.
* It captures voice with **two accelerometers sampled at a high rate**, as vibration through the skull rather than through a microphone.

So the plan: find the Bluetooth characteristic that streams those accelerometer samples, decode them, and run them through `dsp.py`.

---

## 0. Before you start

* Close the Temple app on the phone, or turn the phone's Bluetooth off. A BLE device usually accepts only one connection at a time.
* Allow Bluetooth for your terminal: macOS **System Settings → Privacy & Security → Bluetooth → enable Terminal** (or iTerm/VS Code).
* `temple-voice doctor` should show `bleak` as ok.

## 1. Find it

```bash
temple-voice scan
```

Look for a name containing "Temple" (it gets flagged). On macOS the "address" is a UUID that CoreBluetooth makes up for this Mac. That's fine: use it, or just use the name.

## 2. Map it

```bash
temple-voice explore "Temple"
```

This prints every service and characteristic and saves `dumps/gatt.json`. Look for:
* characteristics with `notify` or `indicate`: data the device pushes, where streams live
* `write` / `write-without-response` characteristics near them: control points (start/stop streaming, set mode)
* standard ones you can ignore: `2a19` battery, `180a` device info, `2a29` manufacturer, `2a26` firmware version

## 3. Sniff while silent, then while talking

```bash
temple-voice sniff "Temple"           # 6 s silent, then 8 s talking; --silent/--talk change the times
```

It subscribes to **every** notify characteristic, records raw packets to `dumps/sniff-*.jsonl`, and prints a table:

```
characteristic                             pkt/s   bytes/s   len talk/silent
0000fff1-0000-1000-8000-00805f9b34fb       400.0     92800   232        3.41  <== likely voice
00002a19-0000-1000-8000-00805f9b34fb         0.1         0     1        1.00
```

The voice stream is the one with a high byte rate (thousands of bytes per second) whose bytes vary more while you talk. Bytes/s also tells you the sample rate: 2 sensors × 3 axes × 2 bytes × 4000 Hz = 48 kB/s, for example.

**If no characteristic is high-rate,** the firmware may only stream when asked. Go to step 4.

## 4. If it won't stream: watch what the official app does

The Temple app has to switch modes somehow (start a session, start voice capture). Capture the phone's own Bluetooth traffic while you use the app, then replay the important write from the laptop.

**iPhone:**
1. Install the Bluetooth logging profile from Apple's developer site ("Bluetooth for iOS" under Profiles and Logs). It needs a free Apple ID.
2. Use the Temple app normally, especially any voice feature, for a minute.
3. Collect a sysdiagnose (both volume buttons + side button briefly) and AirDrop it to the Mac. Open the `.pklg` file inside it in **PacketLogger** (Xcode → Open Developer Tool → Additional Tools).

**Android (easier):**
1. Developer options → **Enable Bluetooth HCI snoop log** → toggle Bluetooth off and on.
2. Use the Temple app.
3. `adb bugreport bug.zip`, then open `FS/data/misc/bluetooth/logs/btsnoop_hci.log` in **Wireshark**.

In the capture, filter on ATT (`btatt`). Look for:
* **Write Request / Write Command** packets sent just before high-rate notifications start. That's the "enable streaming" command. Note the handle/UUID and the hex value.
* The **Handle Value Notification** packets of the stream: their length and first bytes (a counter in the first 1–2 bytes is common).

Put the write in `config.toml` and sniff again:

```toml
[temple]
enable_writes = [{ char = "0000fff2-0000-1000-8000-00805f9b34fb", hex = "01" }]
```

If the app talks to a cloud API rather than streaming raw samples (some wearables only upload processed results), the BLE link may not carry raw accelerometer data at all. Then use `--source mic` with AirPods; nothing else in the setup changes.

## 5. Work out the byte layout

```bash
temple-voice guess dumps/sniff-20261216-103000.jsonl --transcribe
```

For the busiest characteristic it tries every combination of header length (0–8 bytes), footer (0/1/2/4), sample type (int16/int24/int32/float32), byte order, and channels per frame (1/2/3/6/9/12). Each layout is scored on two things: real accelerometer channels are smooth from sample to sample, while a wrong byte alignment gives random jumps; and the voice band should get louder when you talk. Among near-ties it picks the simplest layout. It writes a WAV for each of the top guesses to `dumps/guesses/`, transcribes them, and prints the config for the best one:

```
#1 header=2 footer=0 i16-le x6        ~4000 Hz  smooth=0.991  talk/silent=48.2  -> dumps/guesses/guess1_i16le_h2_f0_x6.wav
     heard: 'one two three four five six seven'
```

**Listen to the WAVs.** The right one sounds like muffled speech, as if heard through a wall. If #2 or #3 sounds better, use that one. Also check:
* `sample_rate` comes from packets per second, so it's only as good as the sniff. Run a longer sniff (`--talk 20`) if speech sounds too fast or too slow.
* If the layout uses 12 channels or more, there may be two characteristics (one per sensor). List both in `characteristics`.
* A rolling counter in the header can be decoded to count dropped packets: set `seq_offset` / `seq_size` in `[temple.decoder]`.

You can try the whole procedure without hardware:

```bash
temple-voice sim-dump tests/fixtures/ask.wav --out dumps/sim.jsonl   # fake Temple with a hidden layout (3-byte header, int16, 6 channels)
temple-voice guess dumps/sim.jsonl --transcribe --engine sherpa --model models/sherpa-onnx-whisper-base.en
```

## 6. Run it

```bash
temple-voice listen --source temple     # transcription only, to check quality
temple-voice run --source temple        # with Rocketizer commands and recording
```

If words come out mangled:
* **Sample rate below ~6 kHz** limits what Whisper can recover. In the tests, speech band-limited to 3.2 kHz loses words, while 8 kHz works almost as well as a mic. Check `explore` for a writable "rate"/"ODR" characteristic, or look in the app capture for a high-rate mode.
* Raise `[vad] start_db` if it triggers on chewing or walking. Lower it if it misses quiet speech.
* Use `stt.model = "medium.en"` if the Mac has the headroom.

## What is safe to do

Reading notifications and replaying the same commands the official app sends is just a second client for your own device's data. Don't write to unknown characteristics by guesswork (no fuzzing), and stay away from firmware-update (DFU) services. A bad write there can brick the device.
