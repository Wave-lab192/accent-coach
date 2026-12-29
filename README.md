# Accent Coach

A fully local English pronunciation coach for General American, tuned for Thai speakers.
It listens to your recording and grades the actual sounds, not just the words.

## What it does

- **Phonemes**: a wav2vec2 phoneme model (`facebook/wav2vec2-lv-60-espeak-cv-ft`, runs on your GPU) is force-aligned
  to the target sentence. Each sound gets a confidence score, and a free decode says what you said instead
  (e.g. `/θ/ → /t/`, or a dropped final consonant).
- **Stress and timing (approximate)**: compares duration, loudness and pitch of each syllable to find the stressed one,
  and compares syllable lengths with the native reference.
- **Intonation**: Praat (parselmouth) pitch tracks for you and the reference, time-aligned by phoneme and drawn on one chart.
- **Connected speech**: notes linking, flap T and elision for the sentence (flaps and dropped t/d in those spots aren't counted as errors).
- **Native reference**: Piper TTS (`en_US-lessac-medium`), generated locally.
- **Feedback**: words and syllables colored green / yellow / red; click a word for target vs. what you said, a plain-English
  mouth tip, and buttons that replay just that word from your recording and from the reference.
- **Audio cleanup**: leading/trailing silence is trimmed and loudness normalized before grading; the UI shows a live mic
  level meter and warns about clipping or a too-quiet recording.
- **Strict grading**: a sound is red when the model heard a different sound (or nothing), and yellow when it was unclear
  or drifting toward its classic confusable partner (l→r, v→w, th→t, ee→i...).
- **Stats / Weak spots**: every attempt and every sound in it is stored in SQLite (`backend/data/coach.db`), grouped
  into Thai-speaker problem areas (L/R, TH, V/W, final consonants, clusters, vowel length...). The Stats tab shows
  accuracy per group and per sound, common mistakes, problem words and a daily trend; the Practice tab suggests your
  3 weakest areas.
- **Custom lines**: "Generate custom line" fills sentence templates from a word bank so the target sound lands at the
  start, middle and end of words and in clusters, then checks the result with the same phoneme pipeline the grader uses.
- **Google Sheet sync** (optional): each attempt and its sounds are appended to a Google Sheet.
- **My week** (home screen): a 7-day coach. Practice sentences show a voice line over each word and the important words in red, then one try without help. Day 1 records a paragraph and builds the week from your weak sounds and voice; days 2-6 each train one habit (learn, ear quiz, words, sentences, one fix at a time); day 7 records the paragraph again and compares.
- **Azure check (optional)**: put your Speech key on line 1 and region on line 2 of `backend/azure_key.txt` (git-ignored). Practice recordings then go to Microsoft, and each wrong, skipped or added word is shown.
- **Training steps** on the Practice tab: 1. Ear warm-up (6 minimal pairs for the target sound, e.g. light/right;
  listening accuracy is tracked apart from speaking) → 2. Listen at 1× → 3. Slow shadow (Piper re-synthesizes the line
  genuinely slower, ~0.75×, not slowed-down playback) → 4. Shadow at 1× → 5. Record & compare → 6. Swap & Say (the same
  line with one word swapped for another that drills the sound, or your own sentence; then record it).
- **Target sound and pass**: pick a target sound group for the line. Pass = every target sound green AND overall ≥ 85.
  **Focus mode** grays out everything except the target sounds.
- **Today's review**: every line practiced with a target comes back after 1, 3, 7, 14, 30 days (a pass on a due line
  moves it up a step, any miss sends it back to 1 day). The Review tab lists what is due.

## Run it (Windows)

```powershell
.\start.ps1
```

Then open https://localhost:5173 (your browser warns about the self-signed certificate once; continue anyway). The first run downloads the phoneme model (~1.3 GB) and the voice (~60 MB).

First-time setup, if you're on a new machine: install Python 3.12, Node 20+, and eSpeak NG
(`winget install eSpeak-NG.eSpeak-NG`), then:

```powershell
cd backend; py -3.12 -m venv .venv; .venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cu126; .venv\Scripts\pip install -r requirements.txt; cd ..
cd frontend; npm install; cd ..
```

## Use it on an iPad (same Wi-Fi)

1. Once, in PowerShell **as administrator**: `New-NetFirewallRule -DisplayName "Accent Coach" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5173 -Profile Private`
2. Run `.\start.ps1` on the PC.
3. In Safari on the iPad open `https://<PC IP address>:5173` (start.ps1 prints it as "Network"), then Show Details -> visit this website.

There is no login: anyone on your home network can open it while it runs.

## ElevenLabs voice (optional)

Put an API key in `backend/elevenlabs_key.txt` (git-ignored) to use an ElevenLabs voice as the reference. Practice sentences are then sent to ElevenLabs, and each clip is cached. Without a key, or if the call fails (offline, quota used up), the local Piper voice is used.

## Google Sheets sync (optional)

1. Create a new Google Sheet. Open **Extensions → Apps Script**.
2. Replace the code with the contents of `sheets/Code.gs` and save.
3. **Deploy → New deployment → Web app**. Execute as: *Me*. Who has access: *Anyone*. Deploy and authorize.
4. Copy the web-app URL (ends in `/exec`) into a new file `backend/sheets_url.txt`.

Each graded attempt is then appended to three tabs, created automatically:

- **Attempts**: attempt_id, time, mode (preset / custom / own), text, overall, phonemes, stress, intonation, focus, missed
- **Sounds**: attempt_id, time, word, target, heard, result (correct / weak / swapped / dropped), position (start / middle / end / cluster), group
- **Ear**: time, pair, played, picked, correct (filled by the listening quiz, coming next)

The local SQLite database is always written first; the sheet is a copy. If you already deployed the old script, paste
the new one and use **Deploy → Manage deployments → Edit → Version: New version** so the URL stays the same.

## Self-test

```powershell
backend\.venv\Scripts\python backend\selftest.py
```

Grades a native TTS clip (must score 85+ and be mostly green) and TTS clips with deliberate Thai-style errors (must be flagged red and score under 60).

`backend\.venv\Scripts\python backend\stresstest.py` checks that words spoken with the stress on the wrong syllable are caught.

`cd backend; .venv\Scripts\python test_training.py` checks the review schedule, target marking, swaps and ear pairs.

`backend\.venv\Scripts\python backend\calibrate.py` re-grades every saved attempt with the current scoring and prints
how consistent the scores are per sentence, to tune thresholds on real recordings.

## Limits

- Stress and intonation scores are approximate and swing between takes; trust phoneme results more.
- The phoneme model was trained on many accents, so once it recognizes a sound it is fairly forgiving. Strictness comes
  from "heard a different sound" (red) and "drifting toward the confusable sound" (yellow), not from fine voice quality.
- Scores come from a model trained on many accents, so it can be harsh on unusual voices. Use the replay buttons to judge by ear.
- US English only for now. A UK version needs an `en-gb` espeak backend and a UK Piper voice (see `ACCENT` in `analyze.py` and `VOICE` in `app.py`).
