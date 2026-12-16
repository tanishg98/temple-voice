# How it works

## Signal path

1. **Packets → frames** (`packets.py`). BLE notifications carry a few to a few hundred bytes. The layout (header, sample type, endianness, channels per frame) is configuration, found by `guess`. Values that straddle two packets are carried over. If the layout has a rolling sequence counter, lost packets are counted and **filled**: the last good frame is held for the missing frames. That keeps the stream's clock right, because otherwise speech gets sped up with each loss, and unlike zeros it doesn't hit the band-pass with a 1 g step. In the evals (5% of 2.5 ms packets lost at random), recognition is about the same with or without filling: Whisper copes with tiny gaps either way. The fill is there so recordings keep their real length and timestamps line up. Longer drop-outs would make it matter more.

2. **Frames → speech** (`dsp.py`, `AccelToAudio`), all streaming:
   * **Band-pass**, 80 Hz up to just under Nyquist, 4th order. This removes gravity (~1 g on whichever axes point down), head turns, walking and breathing. The filter state is primed from the first sample, so gravity doesn't arrive as a huge step. Without that, the auto-gain needed about 20 s to recover.
   * **Strongest axis per sensor.** Skull vibration is close to one-dimensional at each sensor, but which axis depends on how the device sits. A running 3×3 covariance (1 s time constant) gives the dominant eigenvector. The voice is projected onto it, with its sign kept stable between chunks.
   * **Fuse the two sensors.** Polarity is aligned from a running cross-correlation (the second sensor may be mounted mirrored), then the two are averaged. The shared voice adds up and the independent noise partly cancels.
   * **Treble lift** (pre-emphasis 0.85). Bone conduction is bass-heavy.
   * **Auto-gain** with 10 ms attack and 6 s release, capped so the background never rises above about −45 dBFS. Otherwise silence gets amplified into hiss and the VAD can't find pauses.
   * **Resample to 16 kHz.** An overlap-save polyphase resampler, bit-exact against one-shot `resample_poly`, using a rational ratio that tolerates odd measured rates like 8003 Hz.

3. **Utterances** (`vad.py`). The noise floor is the 10th percentile of the last 6 s of frame energies. Speech starts when 6 of the last 12 frames are 9 dB above it, so dips between syllables don't reset the count, and 0.6 s of pre-roll is kept so the first syllable ("Rocketizer") is never clipped. Speech ends after 0.7 s below floor + 5 dB.

4. **Text** (`stt.py`). Local Whisper. faster-whisper gets a vocabulary prompt (Rocketizer, NDR, RTO, AWB, courier names). Common Whisper hallucinations on noise ("thank you", "you") are dropped.

5. **Word fix-ups** (`vocab.py`). Whisper reliably writes courier names and Indian places wrong ("Del Haveri", "Expressbee's", "pink codes", "Putna", "career manager"). A short list of regex fix-ups runs on every transcript before it's parsed or sent. Add your own under `[corrections]`. The evals report the error rate before and after this step.

6. **Commands** (`commands.py`). Fuzzy wake-word match on the first words, then regex intents. These tolerate Whisper's mistakes ("starts recording", "summarized the recording", "top recording").

   Hinglish phrasings ("recording shuru karo", "band karo", "yaad rakhna ki") and Devanagari spellings of the wake word are understood.

7. **Actions** (`app.py`). Transcription runs in a worker thread, and each command runs as its own task. Audio keeps being read and recorded while Rocketizer thinks.

## Rocketizer integration

`POST /api/ws/ask` with `{"q", "user_id", "scope", "channel": "voice", "history"}` returns Server-Sent Events: `step` events (Route, Plan, Find, Remember, Deliver) and then one `answer`. The last two Q&A pairs go back as `history`, so follow-ups like "and Delhi?" work. `POST /api/ws/memory` saves "remember ..." notes to the person's personal memory. Access control is Rocketizer's: answers use the access of `user_id` (default `nikhil`, the admin persona).

Any other system can take the place of Rocketizer: set `[rocketizer] webhook = "http://..."` and each command is POSTed as `{"kind": "ask"|"remember", "text", "user_id"}`. Point it at n8n, Slack or a phone notification.

## Measured

See the evals section of the README and `evals/RESULTS.md`: 6 Whisper models × 9 input conditions (mic, noisy mic, simulated Temple at 16/8/4/3.2 kHz, weak signal, 5% packet loss with and without filling), 75 utterances each. In short: with `small.en`, Temple at 8 kHz or more is as good as a mic (100% of commands understood), with 0 false wakes anywhere. End of speech to command shown: 0.2-0.5 s here with `base.en`, plus the 0.7 s pause that closes an utterance.

## The MacBook-accelerometer route, and its limits

The Apple Silicon IMU (Bosch, behind the Sensor Processing Unit) reports at about 800 Hz at most, so it only sees vibration below about 400 Hz. Speech intelligibility lives at 300–3400 Hz. That's why the X-post experiment slowed the audio 40x: it moves 4 kHz down to 100 Hz, which the sensor can see. It's a real demonstration that chassis vibration carries speech, but it can't be live. `--source macaccel` streams it anyway, which works as a "someone is talking" trigger and as a demo.
