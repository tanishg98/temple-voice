# Evaluation results

75 utterances (3 synthetic voices: gb-alan, us-lessac, us-ryan), 21 of them ordinary sentences that must not trigger. Machine: x86_64 Linux, 4 CPUs, sherpa-onnx int8, 4 threads.

WER = word error rate on the full sentence, straight from Whisper (lower is better); WER fixed = after the logistics word fix-ups in templevoice/vocab.py, which is what the app uses. Wake = commands whose wake word was found. False wake = ordinary sentences that triggered a command (must be 0). Intent = commands understood as the right action. ms = median time to transcribe one utterance on this machine; RTF = compute time / audio time.

| model | condition | WER | WER fixed | wake | false wake | intent | ms | RTF |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| tiny.en | mic | 20.0% | 17.9% | 98% | 0% | 98% | 239 | 0.06 |
| tiny.en | mic_noisy_10dB | 28.3% | 26.6% | 80% | 0% | 78% | 245 | 0.06 |
| tiny.en | temple_16k | 23.4% | 20.3% | 94% | 0% | 93% | 224 | 0.06 |
| tiny.en | temple_8k | 22.2% | 18.6% | 98% | 0% | 96% | 215 | 0.06 |
| tiny.en | temple_4k | 42.2% | 39.9% | 83% | 0% | 72% | 227 | 0.06 |
| tiny.en | temple_3k2 | 58.5% | 57.3% | 63% | 0% | 54% | 223 | 0.06 |
| tiny.en | temple_8k_weak_12dB | 36.1% | 32.6% | 87% | 0% | 72% | 213 | 0.06 |
| tiny.en | temple_8k_5pct_loss | 23.1% | 19.8% | 96% | 0% | 94% | 211 | 0.05 |
| tiny.en | temple_8k_5pct_loss_no_fill | 28.1% | 24.7% | 94% | 0% | 93% | 210 | 0.06 |
| base.en | mic | 11.5% | 9.0% | 100% | 0% | 100% | 366 | 0.09 |
| base.en | mic_noisy_10dB | 17.7% | 13.4% | 96% | 0% | 96% | 351 | 0.09 |
| base.en | temple_16k | 13.4% | 10.9% | 100% | 0% | 100% | 379 | 0.09 |
| base.en | temple_8k | 15.6% | 13.7% | 100% | 0% | 100% | 363 | 0.09 |
| base.en | temple_4k | 28.6% | 27.6% | 87% | 0% | 83% | 361 | 0.09 |
| base.en | temple_3k2 | 45.1% | 45.1% | 72% | 0% | 67% | 383 | 0.10 |
| base.en | temple_8k_weak_12dB | 30.9% | 29.7% | 85% | 0% | 83% | 360 | 0.09 |
| base.en | temple_8k_5pct_loss | 18.6% | 16.5% | 94% | 0% | 94% | 362 | 0.09 |
| base.en | temple_8k_5pct_loss_no_fill | 16.7% | 14.9% | 94% | 0% | 94% | 351 | 0.09 |
| small.en | mic | 7.6% | 4.5% | 100% | 0% | 100% | 1147 | 0.28 |
| small.en | mic_noisy_10dB | 12.8% | 10.6% | 94% | 0% | 94% | 1191 | 0.30 |
| small.en | temple_16k | 8.5% | 6.2% | 100% | 0% | 100% | 1111 | 0.28 |
| small.en | temple_8k | 10.6% | 7.5% | 100% | 0% | 100% | 1243 | 0.31 |
| small.en | temple_4k | 15.6% | 14.1% | 94% | 0% | 91% | 1307 | 0.32 |
| small.en | temple_3k2 | 28.1% | 28.1% | 91% | 0% | 87% | 1353 | 0.33 |
| small.en | temple_8k_weak_12dB | 16.8% | 13.9% | 96% | 0% | 96% | 1296 | 0.33 |
| small.en | temple_8k_5pct_loss | 11.1% | 8.9% | 100% | 0% | 98% | 1151 | 0.31 |
| small.en | temple_8k_5pct_loss_no_fill | 11.3% | 9.4% | 100% | 0% | 100% | 1120 | 0.30 |
| distil-small.en | mic | 11.3% | 10.2% | 100% | 0% | 100% | 468 | 0.12 |
| distil-small.en | mic_noisy_10dB | 16.1% | 14.8% | 94% | 0% | 94% | 505 | 0.13 |
| distil-small.en | temple_16k | 27.4% | 26.0% | 78% | 0% | 78% | 478 | 0.12 |
| distil-small.en | temple_8k | 24.5% | 23.3% | 85% | 0% | 85% | 477 | 0.12 |
| distil-small.en | temple_4k | 26.2% | 25.7% | 89% | 0% | 85% | 492 | 0.13 |
| distil-small.en | temple_3k2 | 36.6% | 36.1% | 91% | 0% | 83% | 534 | 0.13 |
| distil-small.en | temple_8k_weak_12dB | 28.1% | 27.4% | 83% | 0% | 81% | 533 | 0.13 |
| distil-small.en | temple_8k_5pct_loss | 26.4% | 25.3% | 83% | 0% | 83% | 482 | 0.12 |
| distil-small.en | temple_8k_5pct_loss_no_fill | 26.4% | 25.2% | 80% | 0% | 80% | 496 | 0.13 |
| base | mic | 11.6% | 9.5% | 100% | 0% | 98% | 438 | 0.11 |
| base | mic_noisy_10dB | 18.1% | 16.1% | 91% | 0% | 91% | 433 | 0.11 |
| base | temple_16k | 16.5% | 14.8% | 96% | 0% | 93% | 429 | 0.11 |
| base | temple_8k | 21.4% | 18.1% | 91% | 0% | 91% | 413 | 0.11 |
| base | temple_4k | 41.5% | 38.4% | 89% | 0% | 78% | 429 | 0.11 |
| base | temple_3k2 | 58.5% | 56.4% | 67% | 0% | 56% | 398 | 0.10 |
| base | temple_8k_weak_12dB | 33.7% | 31.4% | 87% | 0% | 81% | 398 | 0.10 |
| base | temple_8k_5pct_loss | 19.4% | 16.5% | 94% | 0% | 94% | 403 | 0.10 |
| base | temple_8k_5pct_loss_no_fill | 20.1% | 18.2% | 91% | 0% | 91% | 427 | 0.11 |
| small | mic | 9.5% | 8.5% | 100% | 0% | 100% | 1431 | 0.36 |
| small | mic_noisy_10dB | 13.7% | 13.2% | 93% | 0% | 93% | 1458 | 0.37 |
| small | temple_16k | 9.9% | 8.7% | 96% | 0% | 96% | 1328 | 0.34 |
| small | temple_8k | 9.9% | 9.0% | 100% | 0% | 100% | 1271 | 0.32 |
| small | temple_4k | 18.4% | 17.7% | 100% | 0% | 96% | 1408 | 0.36 |
| small | temple_3k2 | 24.8% | 24.1% | 93% | 0% | 87% | 1412 | 0.35 |
| small | temple_8k_weak_12dB | 19.3% | 18.6% | 93% | 0% | 91% | 1381 | 0.36 |
| small | temple_8k_5pct_loss | 12.0% | 10.9% | 100% | 0% | 100% | 1392 | 0.35 |
| small | temple_8k_5pct_loss_no_fill | 12.5% | 11.6% | 100% | 0% | 100% | 1439 | 0.38 |

## Misses (first 6 per row)

**tiny.en / mic**
- ask -> no wake: 'Rock it eyes of what is our Artio rate this week.'

**tiny.en / mic_noisy_10dB**
- ask -> no wake: 'Rogitizer, are many shipments are stuck in pajla today.'
- ask -> no wake: 'Robteizer, show me COD remittance pending for this month.'
- ask -> no wake: "I think he's a-"
- ask -> no wake: '"Rogitizer," which courier has the most NDR cases in Bihar.'
- ask -> no wake: 'Rock and Tizer, why did we discrepancy charges go up?'
- stop_recording -> no wake: 'I think.'

**tiny.en / temple_16k**
- remember -> no wake: 'Rock and Tizer, note that the E-Car pickup moves to 4 pm.'
- cancel -> wake_only: 'Rocketizer'
- ask -> no wake: 'Hey Rockly ties up what is the status of AWB12345?'
- stop_recording -> no wake: 'Rock it over, stop recording.'

**tiny.en / temple_8k**
- cancel -> wake_only: 'Rocketizer'
- ask -> no wake: 'Rockitiser compared delivery and express these delivery times in the mai.'

**tiny.en / temple_4k**
- ask -> no wake: 'Blockitizer, compared to the area and express these delivery times in Mumbai.'
- ask -> no wake: 'Hey, Wachatizer. What is the status of AWS 12345?'
- start_recording -> ask: 'Rocketizers such according weekly career review.'
- summarize -> no wake: 'Doctortizer, summarize, and recording.'
- repeat -> ask: 'workitizer, you think that.'
- ask -> no wake: 'Rock a Kaiser. How many shipments are stuck in tightness today?'

**tiny.en / temple_3k2**
- ask -> no wake: 'WKYTISER, A MIRI SICKMAN, ARE SUCKING PUTLY TODAY.'
- ask -> no wake: 'I did wait to step until she shows you go up.'
- ask -> no wake: 'Please recognize us what is the status of AOB1 24/5.'
- ask -> wake_only: 'OK, Rocketizer.'
- start_recording -> no wake: 'work sizes start recording weekly video review.'
- start_recording -> no wake: '"Rec advisor" is a recent news, and it\'s a news-reading, called "Prieson-S'

**tiny.en / temple_8k_weak_12dB**
- start_recording -> ask: "Rocketizer records it's moving called pricing things."
- stop_recording -> no wake: 'Rephasize here, stop recording.'
- summarize -> ask: 'Rocketizer, summarize, and recording.'
- repeat -> no wake: 'Lucatizer, repeat that.'
- ask -> no wake: 'what is our RTO rate this week'
- start_recording -> no wake: 'rocket-type, start recording weekly career review.'

**tiny.en / temple_8k_5pct_loss**
- repeat -> no wake: 'Blockitizer, repeat that.'
- ask -> no wake: 'What is our RTO rate this week?'
- cancel -> wake_only: 'Rocketizer'

**tiny.en / temple_8k_5pct_loss_no_fill**
- repeat -> no wake: 'Blockitizer, repeat that.'
- cancel -> wake_only: 'Rocketizer'
- ask -> no wake: 'rocketiles that why did weight discrepancy charges go up?'
- ask -> no wake: 'rocketise up, compared delivery and express these delivery times in the mai.'

**base.en / mic_noisy_10dB**
- ask -> no wake: 'I think, Ruckatizer, how many orders did we ship yesterday?'
- wake_only -> no wake: 'I think this is the video.'

**base.en / temple_4k**
- ask -> no wake: 'shockitizer, compared out of area and express these delivery times in Mumbai.'
- start_recording -> no wake: 'The truckitizer starts recording weekly carrier review.'
- stop_recording -> no wake: 'Rocket time here, stop recording.'
- start_recording -> ask: 'Rocketizer record is called "Christ and Think."'
- ask -> no wake: 'Rositiser, how many shipments are stuck in Putney today?'
- ask -> no wake: 'rocky times of what is our RTO rate this week.'

**base.en / temple_3k2**
- ask -> no wake: 'The other one is not recognized how many shipments are stuck in public today.'
- ask -> no wake: "The truck driver's SONY COG will be less than $2.00 for this month."
- ask -> no wake: 'I was a good appetizer, so I did wait to step and see how this go up.'
- ask -> no wake: 'As a valid driver, compare delivery and express these delivery times in Mumbai.'
- ask -> no wake: 'Hey, Vaquatizer, what is the status of AB12345?'
- start_recording -> no wake: 'The truck driver starts recording weekly carrier review.'

**base.en / temple_8k_weak_12dB**
- ask -> no wake: 'How many orders did we sit yesterday?'
- start_recording -> no wake: "recognizer records that's leaving cold, pricing things."
- summarize -> no wake: 'The clockitizer summarize the recording.'
- repeat -> no wake: 'Locatezer repeat that.'
- ask -> no wake: "The author and author of the author's author's author's author's author's author's author's author's author"
- ask -> no wake: 'Hey, rock-a-tizer. What is the status of AWB12345?'

**base.en / temple_8k_5pct_loss**
- start_recording -> no wake: 'recognizer record this meeting called pricing sync.'
- ask -> no wake: 'What is our RTO rate this week?'
- ask -> no wake: 'rocket tyres and waters are at RTO rate this week.'

**base.en / temple_8k_5pct_loss_no_fill**
- start_recording -> no wake: 'recognizer record this meeting called pricing sync.'
- ask -> no wake: 'What is our RTO rate this week?'
- ask -> no wake: 'Hey Rock, it ties up what is the status of AWB12345?'

**small.en / mic_noisy_10dB**
- ask -> no wake: 'I think we should move the...'
- ask -> no wake: 'Rocky Ties of what is our RTO rate this week'
- ask -> no wake: "Rockvitizer compared Delhivri and Expressby's delivery times in Mumbai."

**small.en / temple_4k**
- stop_recording -> no wake: 'Rocket type error, stop recording!'
- repeat -> ask: 'Rocketizer, the P-Gas'
- ask -> no wake: 'Rofitizer, how many shipments are stuck in Patna today?'
- ask -> no wake: 'How many orders did we fit yesterday?'
- cancel -> ask: 'Rocketizer pencil'

**small.en / temple_3k2**
- stop_recording -> no wake: 'Rocket time here, stop recording!'
- ask -> no wake: 'of the'
- start_recording -> no wake: 'RocketCyper, start recording weekly pernia review.'
- repeat -> ask: 'Rocketizer, the two deaths.'
- ask -> no wake: 'How many siblings are stuck in partner today?'
- ask -> no wake: 'How many orders did we sit yesterday?'

**small.en / temple_8k_weak_12dB**
- ask -> no wake: 'What is our RTO rate this week?'
- ask -> no wake: 'How many shipments are stuck in Patna today?'

**small.en / temple_8k_5pct_loss**
- cancel -> ask: 'Rocketizer, Tamsil'

**distil-small.en / mic_noisy_10dB**
- ask -> no wake: 'Rocky ties of what is our RTO rate this week.'
- ask -> no wake: "Rokvotizer compared Del Hiberi and Expressby's delivery times in Mumbai."
- ask -> no wake: 'A rocket ties up what is the status of A.W.B. 12345.'

**distil-small.en / temple_16k**
- ask -> no wake: ''
- ask -> no wake: ''
- ask -> no wake: ''
- ask -> no wake: ''
- ask -> no wake: ''
- stop_recording -> no wake: ''

**distil-small.en / temple_8k**
- ask -> no wake: ''
- ask -> no wake: ''
- repeat -> no wake: ''
- wake_only -> no wake: ''
- ask -> no wake: ''
- stop_recording -> no wake: ''

**distil-small.en / temple_4k**
- stop_recording -> no wake: 'Rocker tied her, stop recording!'
- summarize -> no wake: 'Sockitizer summarized the recording.'
- wake_only -> no wake: ''
- stop_recording -> no wake: ''
- summarize -> no wake: 'Rockicizer summarized the recording.'
- repeat -> ask: 'Rocketizer, the P gas.'

**distil-small.en / temple_3k2**
- ask -> no wake: 'Ruckitizer compared Delaware and expressed these delivery times in Mumbai.'
- start_recording -> ask: 'Rockatizer, Rutter, this meeting called Price and St.'
- stop_recording -> no wake: 'Rocket time here, stop recording.'
- summarize -> no wake: 'Sockitizer summarized the recording.'
- start_recording -> ask: "Rockitizer referred this meeting called Christ 'Sinks!'"
- repeat -> ask: 'Rocketizer, the two deaths.'

**distil-small.en / temple_8k_weak_12dB**
- ask -> no wake: ''
- start_recording -> ask: "Ruckettizer, records, it's meeting called pricing things."
- summarize -> no wake: ''
- ask -> no wake: ''
- stop_recording -> no wake: ''
- summarize -> no wake: 'Rockicizer summarized the recording.'

**distil-small.en / temple_8k_5pct_loss**
- ask -> no wake: ''
- ask -> no wake: ''
- stop_recording -> no wake: ''
- remember -> no wake: ''
- ask -> no wake: ''
- ask -> no wake: ''

**distil-small.en / temple_8k_5pct_loss_no_fill**
- ask -> no wake: ''
- stop_recording -> no wake: ''
- cancel -> no wake: ''
- wake_only -> no wake: ''
- ask -> no wake: ''
- ask -> no wake: ''

**base / mic**
- start_recording -> ask: 'Rocketize a record this meeting called pricing sync.'

**base / mic_noisy_10dB**
- ask -> no wake: 'I think the Rocketizer, how many orders did we ship yesterday?'
- ask -> no wake: 'I think Rocketizer compare Delivery and Xpressbees delivery times in Mumbai.'
- summarize -> no wake: 'Rocket Tyser summarized the recording.'
- wake_only -> no wake: 'I think Rocketizer'
- ask -> no wake: 'Rocket eyes on what is our RTO rate this week.'

**base / temple_16k**
- cancel -> no wake: 'Ragnetizer, cancel.'
- ask -> no wake: 'What is our RTO rate this week?'
- start_recording -> ask: 'Rocketize at start recording weekly career review.'
- cancel -> ask: "Rocketizer can't solve."

**base / temple_8k**
- start_recording -> no wake: 'Ragnarizer record this meeting called pricing sync.'
- ask -> no wake: 'What is our RTO rate this week?'
- repeat -> no wake: 'rocket'
- wake_only -> no wake: 'rocket'
- ask -> no wake: 'Hey Rockley-Ties, what is the status of AWB12345?'

**base / temple_4k**
- start_recording -> ask: 'Rocketizer records a meaning called "pricings" in sync.'
- stop_recording -> no wake: 'Rocket time here, stop recording.'
- repeat -> no wake: 'Work a tiger with his back.'
- cancel -> ask: 'Rocketizer pencil.'
- ask -> no wake: 'What is our RTO race this week?'
- ask -> no wake: 'What is the status of AW-UV12345?'

**base / temple_3k2**
- ask -> no wake: 'Worker title, are many shipments, are stuck in puttman today.'
- ask -> no wake: 'recognizer can pay a total of around expressive delivery times in Mumbai.'
- ask -> no wake: "Please recognize her, but it's a status of either the B12345."
- start_recording -> no wake: 'work sizes such as coding quickly through your review.'
- start_recording -> ask: 'Rocketizer, Rocketizer, rocket, decision-could, type-in thing.'
- stop_recording -> no wake: 'Rucket time here, that recording.'

**base / temple_8k_weak_12dB**
- ask -> no wake: 'Ragnaryses, how many shipments are stuck in putt-mock today?'
- start_recording -> no wake: 'Ragnarizer records a meeting called pricing sync.'
- stop_recording -> no wake: 'R R R'
- cancel -> no wake: 'R R.'
- ask -> no wake: 'What is our archaeo rate this week?'
- start_recording -> ask: 'Rocketizer, record this eating called pricing thing.'

**base / temple_8k_5pct_loss**
- stop_recording -> no wake: 'Ragnarizer, stop recording.'
- ask -> no wake: 'What is our RTO rate this week?'
- summarize -> no wake: 'Rocket Tyser summarized the recording.'

**base / temple_8k_5pct_loss_no_fill**
- ask -> no wake: 'R R R'
- ask -> no wake: 'Pay recognizer, what is the status of AWB12345?'
- stop_recording -> no wake: 'Ragnetizer, stop recording.'
- ask -> no wake: 'What is our RTO rate this week?'
- repeat -> no wake: 'rocket'

**small / mic_noisy_10dB**
- ask -> no wake: 'I think the Rocketizer, a many shipments are stuck in Puttna today.'
- summarize -> no wake: 'Rokatizer summarized the recording.'
- wake_only -> no wake: "I think it's a good thing for you to"
- ask -> no wake: 'Rocky Ties and Watches are out to your rate this week.'

**small / temple_16k**
- ask -> no wake: 'What is our RTO rate this week?'
- ask -> no wake: 'Why did weight discrepancy charges go up?'

**small / temple_4k**
- repeat -> ask: 'Rocketizer, the Peek-Ax.'
- cancel -> ask: 'Rocketizer Pencil'

**small / temple_3k2**
- start_recording -> ask: 'Rocketizer, Retter, this leading called Pryson Sint.'
- start_recording -> no wake: 'Rocker Cipher, start recording weekly Pernier review.'
- start_recording -> ask: 'Rocketizer, registered this meeting called Price and Sink.'
- ask -> no wake: 'Rossitizer, how many shipments are stuck in partner today?'
- ask -> no wake: 'Locking side of what is our RTO race this week.'
- ask -> no wake: "Rokkotizer compared Delhidry and Expressby's Delivery Times in Remise."

**small / temple_8k_weak_12dB**
- ask -> no wake: 'What is our RTO rate this week?'
- start_recording -> ask: "The Rocketizer records it's leaving called pricing things."
- stop_recording -> no wake: 'Rockets out of her, stop recording.'
- ask -> no wake: 'Why did we just prep and see charges go up?'
- ask -> no wake: 'How many shipments are stuck in Puttnet today?'

