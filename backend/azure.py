"""Optional Azure Pronunciation Assessment (REST, short audio): which word was wrong, and which sound."""
import base64
import io
import json
from pathlib import Path

import numpy as np
import requests
import soundfile as sf

from tips import tip_for

KEY_FILE = Path(__file__).parent / "azure_key.txt"  # git-ignored: line 1 the key, line 2 the region
# shortcut: strictness picked by judgement, not measured; retune once real takes exist
WORD_OK, SOUND_OK = 80, 60


def config():
    lines = KEY_FILE.read_text(encoding="utf-8-sig").split() if KEY_FILE.exists() else []
    return (lines[0], lines[1].lower()) if len(lines) >= 2 else None


def check(wav, text):
    """wav: 16 kHz mono float. None = no key. {"error": ...} = Azure could not answer."""
    cfg = config()
    if not cfg:
        return None
    buf = io.BytesIO()
    sf.write(buf, np.asarray(wav), 16000, format="WAV", subtype="PCM_16")
    params = {"ReferenceText": text, "GradingSystem": "HundredMark", "Granularity": "Phoneme",
              "Dimension": "Comprehensive", "EnableMiscue": "True", "PhonemeAlphabet": "IPA", "NBestPhonemeCount": 3}
    try:
        r = requests.post(
            f"https://{cfg[1]}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1",
            params={"language": "en-US", "format": "detailed"}, data=buf.getvalue(), timeout=30,
            headers={"Ocp-Apim-Subscription-Key": cfg[0], "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
                     "Pronunciation-Assessment": base64.b64encode(json.dumps(params).encode()).decode()})
        r.raise_for_status()
        return parse(r.json())
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        print("Azure check failed:", type(e).__name__, getattr(getattr(e, "response", None), "status_code", ""))
        return {"error": "Azure did not answer, so this try used the basic check."}


def _get(node, key):
    return node.get(key, node.get("PronunciationAssessment", {}).get(key))


def parse(reply):
    """Strict: every word must be there, nothing extra, each word and each sound clear."""
    if reply.get("RecognitionStatus") != "Success":
        return {"passed": False, "words": [], "tip": "I didn’t hear the sentence. Say all of it, clearly."}
    words, worst = [], None
    for w in reply["NBest"][0]["Words"]:
        error, score = _get(w, "ErrorType") or "None", _get(w, "AccuracyScore")
        sounds = [(_get(p, "AccuracyScore"), p) for p in w.get("Phonemes", [])]
        low = min(sounds, key=lambda s: s[0], default=None)
        if error == "Omission":
            status = "missed"
        elif error == "Insertion":
            status = "extra"
        elif error == "Mispronunciation" or score < WORD_OK or (low and low[0] < SOUND_OK):
            status = "wrong"
        else:
            status = "ok"
        words.append({"text": w["Word"], "status": status})
        if status == "wrong" and low and (worst is None or low[0] < worst[0]):
            best = (_get(low[1], "NBestPhonemes") or [{}])[0].get("Phoneme")
            worst = (low[0], w["Word"], low[1].get("Phoneme", ""), best)
    missed = [w["text"] for w in words if w["status"] == "missed"]
    extra = [w["text"] for w in words if w["status"] == "extra"]
    if missed:
        tip = f"You skipped “{missed[0]}”. Say every word."
    elif worst:
        _, word, p, heard = worst
        heard = heard if heard != p else None
        tip = f"Fix “{word}”. " + (tip_for(p, heard or p) if p else "Say it slowly, then at normal speed.")
    elif extra:
        tip = f"You added “{extra[0]}”. Say only what’s on screen."
    elif any(w["status"] == "wrong" for w in words):
        tip = f"Say “{next(w['text'] for w in words if w['status'] == 'wrong')}” again, slowly and clearly."
    else:
        tip = "Every word was clear."
    return {"passed": bool(words) and all(w["status"] == "ok" for w in words), "words": words, "tip": tip}
