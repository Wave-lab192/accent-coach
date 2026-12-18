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
import gen
import stats
from sentences import SENTENCES

ROOT = Path(__file__).parent
DATA = ROOT / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
HISTORY = DATA / "history.csv"  # old CSV log, imported into SQLite by import_history.py
SHEETS_URL_FILE = ROOT / "sheets_url.txt"  # paste your Apps Script web-app URL here (git-ignored)
VOICE = "en_US-lessac-medium"  # shortcut: one US voice; a UK toggle would add en_GB-alba-medium
VOICE_URL = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/{VOICE}"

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
async def assess(text: str = Form(...), audio: UploadFile = File(...), mode: str = Form("preset"), focus: str = Form("")):
    text = text.strip()
    if not analyze.target_words(text):
        raise HTTPException(400, "Sentence has no words.")
    wav, sr = sf.read(io.BytesIO(await audio.read()), dtype="float32")
    if sr != analyze.SR or wav.ndim != 1:
        raise HTTPException(400, "Expected 16 kHz mono WAV.")
    if len(wav) < analyze.SR * 0.5 or np.abs(wav).max() < 0.01:
        raise HTTPException(400, "Recording is empty or too quiet. Check your microphone.")
    wav, quality = analyze.clean_audio(wav)
    name = f"user_{int(time.time() * 1000)}.wav"
    sf.write(AUDIO / name, wav, analyze.SR)  # trimmed version, so replay timestamps match the analysis
    ref_url, ref_an = reference(text)
    try:
        result = analyze.grade(analyze.analyze_audio(wav, text), ref_an, text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    result |= {"user_audio": f"/audio/{name}", "ref_audio": ref_url, "text": text, "audio_quality": quality}
    attempt, sounds = stats.save_attempt(result, mode, focus)
    sync_sheet({"attempt": attempt, "sounds": sounds})
    return result


@app.get("/api/history")
def history():
    return stats.history()


@app.get("/api/stats")
def get_stats():
    return stats.summary()


class GenReq(BaseModel):
    group: str = "weakest"


@app.get("/api/groups")
def groups():
    return list(stats.GROUPS)


@app.post("/api/generate")
def generate(req: GenReq):
    group = req.group
    if group == "weakest":
        weak = stats.summary()["weakest"]
        group = weak[0]["name"] if weak else "L / R"
    if group not in stats.GROUPS and group not in analyze.ENGLISH:
        raise HTTPException(400, f"Unknown sound group: {group}")
    return gen.generate(group)


def sync_sheet(payload):
    """Best-effort push to the Google Sheet; SQLite is the source of truth."""
    if SHEETS_URL_FILE.exists() and SHEETS_URL_FILE.read_text().strip():
        threading.Thread(target=_post_sheet, args=(SHEETS_URL_FILE.read_text().strip(), payload), daemon=True).start()


def _post_sheet(url, payload):
    try:
        requests.post(url, data=json.dumps(payload, ensure_ascii=False), timeout=30)
    except requests.RequestException as e:
        print("Google Sheets sync failed:", e)