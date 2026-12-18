import csv
import hashlib
import io
import json
import threading
import time
import wave
from pathlib import Path

import numpy as np
import parselmouth
import requests
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import analyze
from sentences import SENTENCES

ROOT = Path(__file__).parent
DATA = ROOT / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
HISTORY = DATA / "history.csv"
SHEETS_URL_FILE = ROOT / "sheets_url.txt"  # paste your Apps Script web-app URL here (git-ignored)
VOICE = "en_US-lessac-medium"  # shortcut: one US voice; a UK toggle would add en_GB-alba-medium
VOICE_URL = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/{VOICE}"
FIELDS = ["time", "text", "overall", "phonemes", "stress", "intonation", "issues"]

app = FastAPI()
app.mount("/audio", StaticFiles(directory=AUDIO), name="audio")
_voice = None
_ref_cache: dict[str, dict] = {}


def piper_voice():
    global _voice
    if _voice is None:
        from piper_tts import PiperVoice
        for ext in (".onnx", ".onnx.json"):
            p = DATA / (VOICE + ext)
            if not p.exists():
                r = requests.get(VOICE_URL + ext, timeout=120)
                r.raise_for_status()
                p.write_bytes(r.content)
        _voice = PiperVoice.load(str(DATA / (VOICE + ".onnx")))
    return _voice


def load16k(path):
    return parselmouth.Sound(str(path)).convert_to_mono().resample(analyze.SR).values[0].astype(np.float32)


def reference(text):
    key = hashlib.sha1(text.encode()).hexdigest()[:12]
    path = AUDIO / f"ref_{key}.wav"
    if not path.exists():
        with wave.open(str(path), "wb") as wf:
            piper_voice().synthesize_wav(text, wf)
    if key not in _ref_cache:
        _ref_cache[key] = analyze.analyze_audio(load16k(path), text)
    return f"/audio/{path.name}", _ref_cache[key]


class RefReq(BaseModel):
    text: str


@app.get("/api/sentences")
def sentences():
    return SENTENCES


@app.post("/api/reference")
def ref(req: RefReq):
    url, _ = reference(req.text.strip())
    return {"audio": url}


@app.post("/api/assess")
async def assess(text: str = Form(...), audio: UploadFile = File(...)):
    text = text.strip()
    if not analyze.target_words(text):
        raise HTTPException(400, "Sentence has no words.")
    wav, sr = sf.read(io.BytesIO(await audio.read()), dtype="float32")
    if sr != analyze.SR or wav.ndim != 1:
        raise HTTPException(400, "Expected 16 kHz mono WAV.")
    if len(wav) < analyze.SR * 0.5 or np.abs(wav).max() < 0.01:
        raise HTTPException(400, "Recording is empty or too quiet. Check your microphone.")
    name = f"user_{int(time.time() * 1000)}.wav"
    sf.write(AUDIO / name, wav, analyze.SR)
    ref_url, ref_an = reference(text)
    try:
        result = analyze.grade(analyze.analyze_audio(wav, text), ref_an, text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    result |= {"user_audio": f"/audio/{name}", "ref_audio": ref_url, "text": text}
    log_attempt(text, result)
    return result


@app.get("/api/history")
def history():
    if not HISTORY.exists():
        return []
    with HISTORY.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def log_attempt(text, result):
    s = result["scores"]
    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "text": text, "overall": s["overall"], "phonemes": s["phonemes"],
           "stress": s["stress"], "intonation": s["intonation"], "issues": "; ".join(result["issues"])}
    new = not HISTORY.exists()
    with HISTORY.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    if SHEETS_URL_FILE.exists() and SHEETS_URL_FILE.read_text().strip():
        # The CSV is the source of truth; Sheets sync is best-effort in the background.
        threading.Thread(target=_post_sheet, args=(SHEETS_URL_FILE.read_text().strip(), row), daemon=True).start()


def _post_sheet(url, row):
    try:
        requests.post(url, data=json.dumps(row), timeout=20)
    except requests.RequestException as e:
        print("Google Sheets sync failed:", e)
