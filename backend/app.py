import copy
import hashlib
import io
import json
import random
import re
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
import azure
import coach
import ear
import gen
import stats
import voice
from sentences import SENTENCES

ROOT = Path(__file__).parent
DATA = ROOT / "data"
AUDIO = DATA / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
HISTORY = DATA / "history.csv"  # old CSV log, imported into SQLite by import_history.py
SHEETS_URL_FILE = ROOT / "sheets_url.txt"  # paste your Apps Script web-app URL here (git-ignored)
VOICE = "en_US-lessac-medium"  # shortcut: one US voice; a UK toggle would add en_GB-alba-medium
VOICE_URL = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/{VOICE}"

EL_KEY_FILE = ROOT / "elevenlabs_key.txt"  # optional, git-ignored; without it the local Piper voice is used
EL_VOICE = "XrExE9yKIg1WjnnlVkGX"  # "Matilda", American, educational

app = FastAPI()
app.mount("/audio", StaticFiles(directory=AUDIO), name="audio")
_voice = None
_ref_cache: dict[str, dict] = {}
_unfair: dict[str, list[bool]] = {}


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


def elevenlabs(text, speed, path):
    """Save an ElevenLabs clip to path. False (no key, quota, offline) means: use Piper."""
    key = EL_KEY_FILE.read_text().strip() if EL_KEY_FILE.exists() else ""
    if not key:
        return False
    try:
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}?output_format=pcm_16000",
                          headers={"xi-api-key": key}, timeout=60,
                          json={"text": text, "model_id": "eleven_multilingual_v2", "voice_settings": {"speed": speed}})
        r.raise_for_status()
    except requests.RequestException as e:
        print("ElevenLabs failed, using the local voice:", e, getattr(e.response, "text", "")[:300])
        return False
    sf.write(path, np.frombuffer(r.content, np.int16), 16000)
    return True


def tts(text, speed=1.0):
    with analyze.LOCK:  # no half-written clips; Piper shares espeak
        return _tts(text, speed)


def _tts(text, speed):
    """Piper reference clip. speed < 1 is genuinely slower speech (longer phones), not slowed-down playback."""
    key = hashlib.sha1(text.encode()).hexdigest()[:12]
    name = f"ref_{key}" + ("" if speed == 1.0 else f"_x{speed:g}")
    path = AUDIO / f"{name}_el.wav"
    if EL_KEY_FILE.exists() and (path.exists() or elevenlabs(text, speed, path)):
        return path.stem, path
    path = AUDIO / f"{name}.wav"
    if not path.exists():
        from piper_tts.config import SynthesisConfig
        with wave.open(str(path), "wb") as wf:
            # Piper's speech length grows slower than length_scale (measured: 1.33 -> ~1.18x), so overshoot:
            # 0.75x speed -> length_scale 1.5 -> ~1.33x longer speech. Less duration noise keeps the tempo even.
            ls = 1 + (1 / speed - 1) * 1.5
            cfg = SynthesisConfig(length_scale=ls, noise_w_scale=0.3) if speed != 1.0 else None
            piper_voice().synthesize_wav(text, wf, syn_config=cfg)
    return path.stem, path


def be_fair(result, ref_an, text):
    """A sound the checker marks wrong even for the coach's own voice is never a fail for the learner."""
    if text not in _unfair:
        ref = copy.deepcopy(ref_an)
        _unfair[text] = [p["status"] == "red" for w in analyze.grade(ref, ref_an, text)["words"] for p in w["phones"]]
    for p, unfair in zip((p for w in result["words"] for p in w["phones"]), _unfair[text]):
        if unfair and p["status"] == "red":
            p["status"] = "yellow"


def reference(text):
    key, path = tts(text)
    if key not in _ref_cache:
        _ref_cache[key] = analyze.analyze_audio(load16k(path), text)
    return f"/audio/{path.name}", _ref_cache[key]


# words said lightly in General American; everything else gets stressed
FUNCTION_WORDS = set("""a an the i you he she it we they me him her us them my your his its our their this that these those
to in on at of for from with by as into about than and or but so if because
am is are was were be been being do does did have has had can could will would shall should may might must
i'm you're he's she's it's we're they're i've you've we've they've i'll you'll he'll she'll we'll they'll i'd there some just""".split())


@app.get("/api/guide")
def guide(text: str):
    """Per word: should it be stressed, and the coach voice's pitch shape over it (same clip /api/reference plays)."""
    text = text.strip()
    if not analyze.target_words(text):
        raise HTTPException(400, "Sentence has no words.")
    try:
        _, an = reference(text)  # cached in _ref_cache
    except ValueError as e:
        raise HTTPException(400, str(e))
    t, st = an["pitch_t"], an["pitch_st"]
    voiced = ~np.isnan(st)
    lo, hi = np.percentile(st[voiced], [5, 95]) if voiced.any() else (0, 0)
    aligned, tokens, words = iter(an["words"]), text.split(), []
    for token in tokens:
        parts = [next(aligned) for _ in re.findall(r"[A-Za-z][A-Za-z']*", token)]  # same split as target_words
        line = []
        if parts:
            m = voiced & (t >= parts[0]["phones"][0]["start"]) & (t < parts[-1]["phones"][-1]["end"])
            if m.any():
                grid = np.linspace(t[m][0], t[m][-1], int(np.clip(m.sum() // 5, 6, 12)))
                y = (np.interp(grid, t[m], st[m]) - lo) / (hi - lo + 1e-9)
                line = [round(float(v), 2) for v in np.clip(y, 0, 1)]
        bare = re.sub(r"[^a-z']", "", token.lower().replace("\u2019", "'"))
        stress = len(tokens) > 1 and bool(parts) and bare not in FUNCTION_WORDS
        words.append({"text": token, "stress": stress, "line": line})
    # red only on the few words the coach lifts highest, or everything looks important
    stressed = sorted((w for w in words if w["stress"]), key=lambda w: max(w["line"], default=0), reverse=True)
    for w in stressed[2 if len(words) <= 6 else 3:]:
        w["stress"] = False
    return {"words": words}


class RefReq(BaseModel):
    text: str
    speed: float = 1.0


@app.get("/api/sentences")
def sentences():
    return SENTENCES


@app.post("/api/reference")
def ref(req: RefReq):
    if not 0.5 <= req.speed <= 1.0:
        raise HTTPException(400, "speed must be between 0.5 and 1.0")
    _, path = tts(req.text.strip(), req.speed)
    return {"audio": f"/audio/{path.name}"}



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
    if mode in ("word", "lesson"):
        be_fair(result, ref_an, text)
    result |= judge(result, focus.strip(), mode)
    if mode != "check" and (cloud := azure.check(wav, text)):  # the paragraph check stays local, so day 1 and 7 compare
        result["azure"] = cloud
        if "passed" in cloud:
            if result["passed"] is not None and mode != "word" and not cloud["passed"]:
                stats.review_update(text, result["focus"], False)
            result["passed"] = cloud["passed"]
    if mode == "melody":
        you, native = voice.pitch_range(wav), voice.pitch_range(load16k(AUDIO / Path(ref_url).name))
        result["range"] = None if you is None or native is None else {"you": round(you, 1), "native": round(native, 1)}
    if mode == "check":
        result["checkup"] = checkup(result, voice.report(wav, load16k(AUDIO / Path(ref_url).name)))
    attempt, sounds = stats.save_attempt(result, mode, focus)
    sync_sheet({"attempt": attempt, "sounds": sounds})
    return result


def checkup(result, voice_report):
    """Weak spots inside this one reading: score per sound group, worst first, with the words that missed."""
    groups = {}
    for w in result["words"]:
        ps = [p["p"] for p in w["phones"]]
        for i, p in enumerate(w["phones"]):
            for g in stats.groups_of(p["p"], stats.position(ps, i)):
                if g != "Other":
                    hits = groups.setdefault(g, [])
                    hits.append(({"green": 1.0, "yellow": 0.5}.get(p["status"], 0.0), w["text"]))
    rows = [{"name": g, "accuracy": round(100 * sum(s for s, _ in h) / len(h)),
             "words": list(dict.fromkeys(t for s, t in h if s < 1))[:6]} for g, h in groups.items()]
    return {"groups": sorted((r for r in rows if r["words"]), key=lambda r: r["accuracy"])[:3], "voice": voice_report}


PASS_OVERALL = 85


def judge(result, focus, mode="preset"):
    """Mark the drilled sounds, decide pass (every target sound green AND overall >= 85) and schedule the review."""
    if not focus:
        return {"focus": "", "passed": None, "next_review_days": None}
    targets = []
    for w in result["words"]:
        ps = [p["p"] for p in w["phones"]]
        for i, p in enumerate(w["phones"]):
            p["target"] = stats.is_target(focus, ps, i)
            if p["target"]:
                targets.append(p)
    if not targets:
        return {"focus": focus, "passed": None, "next_review_days": None}
    if mode in ("word", "lesson"):  # coach drills: one thing at a time, only a clearly wrong target sound fails
        passed = all(p["status"] != "red" for p in targets)
        days = stats.review_update(result["text"], focus, passed) if mode == "lesson" else None
        return {"focus": focus, "passed": passed, "next_review_days": days}
    off = [f"/{p['p']}/ in “{w['text']}”" for w in result["words"] for p in w["phones"] if p.get("target") and p["status"] != "green"]
    passed = not off and result["scores"]["overall"] >= PASS_OVERALL
    return {"focus": focus, "passed": passed, "targets_off": off,
            "next_review_days": stats.review_update(result["text"], focus, passed)}


@app.get("/api/plan")
def get_plan():
    return {"plan": coach.load()}


class DayReq(BaseModel):
    day: int
    score: int
    move: float | None = None  # pitch movement, semitones
    weak: list[str] = []
    flat: bool = False


@app.post("/api/plan/done")
def plan_done(req: DayReq):
    if not 1 <= req.day <= 7:
        raise HTTPException(400, "day must be 1-7")
    old = [g["name"] for g in stats.summary()["weakest"]]
    return {"plan": coach.finish(req.day, req.score, req.move, req.weak, req.flat, old)}


@app.get("/api/lesson")
def lesson(focus: str):
    if focus not in coach.LESSONS:
        raise HTTPException(404, "No lesson for that sound.")
    return coach.lesson(focus)


@app.get("/api/review")
def review():
    return {"due": stats.review_due(), "all": stats.review_all()}


@app.get("/api/ear")
def ear_item(focus: str = ""):
    group = ear.group_for(focus)
    if not group:
        weak = [g["name"] for g in stats.ear_summary() + stats.summary()["weakest"]]
        group = weak[0] if weak else random.choice(list(ear.PAIRS))
    item = ear.pick(group)
    _, path = tts(item["played"] + ".")
    return item | {"audio": f"/audio/{path.name}"}


class EarReq(BaseModel):
    group: str
    pair: str
    played: str
    picked: str


@app.post("/api/ear")
def ear_answer(req: EarReq):
    row = stats.save_ear(req.pair, req.group, req.played, req.picked)
    sync_sheet({"ear": [row]})
    return row


class SwapReq(BaseModel):
    text: str
    focus: str = ""


@app.post("/api/swaps")
def swaps(req: SwapReq):
    return gen.swaps(req.text.strip(), req.focus)


@app.get("/api/history")
def history():
    return stats.history()


@app.get("/api/stats")
def get_stats():
    return stats.summary() | {"ear": stats.ear_summary()}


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