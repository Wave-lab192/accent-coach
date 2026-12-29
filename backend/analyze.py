"""Pronunciation analysis: wav2vec2 phoneme CTC + forced alignment + pitch/stress."""
import os
import re
import threading

os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", r"C:\Program Files\eSpeak NG\libespeak-ng.dll")

import numpy as np
import parselmouth
import torch
from phonemizer.backend import EspeakBackend
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

from tips import FLAT_STRESS_TIP, tip_for

_LOCAL = os.path.join(os.path.dirname(__file__), "models", "wav2vec2")
MODEL_ID = _LOCAL if os.path.exists(os.path.join(_LOCAL, "pytorch_model.bin")) else "facebook/wav2vec2-lv-60-espeak-cv-ft"
ACCENT = "en-us"  # shortcut: US only; a UK toggle means building a second EspeakBackend("en-gb")
SR = 16000
FRAME = 0.02  # wav2vec2 frame hop in seconds
DEV = "cuda" if torch.cuda.is_available() else "cpu"

_proc = Wav2Vec2Processor.from_pretrained(MODEL_ID)
_model = Wav2Vec2ForCTC.from_pretrained(MODEL_ID).to(DEV).eval()
if DEV == "cuda":
    _model.half()
VOCAB = _proc.tokenizer.get_vocab()
ID2TOK = {i: t for t, i in VOCAB.items()}
BLANK = _proc.tokenizer.pad_token_id
_espeak = EspeakBackend(ACCENT, with_stress=True)
VOWEL_CHARS = set("aeiouɪʊɛæɑɔʌəɚɜɐᵻɒ")
# General American phone set. The model's vocab also has multilingual combos (ɑːɹ, ɛɹ, iə, ju...) that it
# emits inconsistently for English, so targets and decoded output are both split into these units.
ENGLISH = {
    "p", "b", "t", "d", "k", "ɡ", "f", "v", "θ", "ð", "s", "z", "ʃ", "ʒ", "h", "tʃ", "dʒ", "m", "n", "ŋ",
    "l", "ɹ", "j", "w", "ɾ", "ʔ", "iː", "i", "ɪ", "eɪ", "ɛ", "æ", "ɑː", "ɔː", "ɔ", "oʊ", "ʊ", "uː", "ʌ",
    "ə", "ɚ", "ɜː", "aɪ", "aʊ", "ɔɪ", "ᵻ", "ɐ", "əl", "n̩",
} & set(VOCAB)
MAXTOK = max(len(t) for t in ENGLISH)


def split_english(s):
    """Greedy longest-match of an IPA string onto ENGLISH; None if it doesn't fully decompose."""
    out, i = [], 0
    while i < len(s):
        n = next((n for n in range(min(MAXTOK, len(s) - i), 0, -1) if s[i:i + n] in ENGLISH), 0)
        if not n:
            return None
        out.append(s[i:i + n])
        i += n
    return out


# Probability mass of a combo token (e.g. "ɑːɹ") also counts as evidence for its parts ("ɑː", "ɹ").
ALT = {t: [VOCAB[t]] for t in ENGLISH}
for _tok, _id in VOCAB.items():
    _parts = split_english(_tok) if _tok not in ENGLISH else None
    if _parts and len(_parts) > 1:
        for _p in {_parts[0], _parts[-1]}:
            ALT[_p].append(_id)

# Substitutions that are normal in native General American speech -> not an error.
OK_VARIANTS = {
    ("t", "ɾ"), ("d", "ɾ"), ("ɾ", "t"), ("ɾ", "d"),
    ("ə", "ɪ"), ("ə", "ᵻ"), ("ə", "ɐ"), ("ə", "ʌ"), ("ɪ", "ə"), ("ɪ", "ᵻ"), ("ᵻ", "ɪ"), ("ᵻ", "ə"),
    ("ɐ", "ə"), ("ɐ", "ʌ"), ("ʌ", "ɐ"), ("ɚ", "ɜː"), ("ɜː", "ɚ"), ("i", "iː"), ("i", "ɪ"),
    ("ɑː", "ɔː"), ("ɔː", "ɑː"), ("ɑː", "ɑ"), ("ə", "ɚ"), ("ɚ", "ə"),
}

CONFUSE = {
    "l": "ɹ n", "ɹ": "l w", "θ": "t s f ð", "ð": "d z v", "v": "w f b", "w": "v", "iː": "ɪ", "ɪ": "iː ɛ",
    "æ": "ɛ ɑː", "z": "s", "s": "ʃ θ", "ʃ": "s tʃ", "tʃ": "ʃ", "dʒ": "tʃ j", "n": "ŋ l",
    "ŋ": "n", "t": "d", "d": "t", "k": "ɡ", "ɡ": "k", "p": "b", "b": "p", "ʊ": "uː", "uː": "ʊ",
    "f": "p", "ʒ": "ʃ dʒ",
}
CONFUSE = {k: v.split() for k, v in CONFUSE.items()}

# Calibrated on 167 real takes vs. native TTS: once the model recognizes a sound its posterior is high for
# both, so strictness comes from the rival check: native speech rarely gives the confusable sound >25% (ɛ/æ and s/z left out: the reference voice itself blurs them).
G_OK = 0.5
RIVAL_YELLOW = 0.25
SLIP_GOP = 0.7  # see grade(): decoder disagreed but the aligner found the target clearly


def is_vowel(tok):
    return tok[0] in VOWEL_CHARS


def tokenize_ipa(ipa):
    """Greedy longest-match of espeak IPA onto the English phone set; returns [(phone, stress)]."""
    ipa = ipa.replace("iə", "i")  # espeak's "really" = ɹiəli; Americans say a plain i there
    out, stress, i = [], 0, 0
    while i < len(ipa):
        c = ipa[i]
        if c in "ˈˌ":
            stress = 1 if c == "ˈ" else 2
            i += 1
            continue
        for n in range(min(MAXTOK, len(ipa) - i), 0, -1):
            if ipa[i:i + n] in ENGLISH:
                tok = ipa[i:i + n]
                out.append((tok, stress if is_vowel(tok) else 0))
                if is_vowel(tok):
                    stress = 0
                i += n
                break
        else:
            i += 1  # symbol the model doesn't know (e.g. tie bar): skip
    return out


LOCK = threading.RLock()  # espeak and the model break when two requests use them at once


def target_words(text):
    with LOCK:
        return _target_words(text)


def _target_words(text):
    words = re.findall(r"[A-Za-z][A-Za-z']*", text)
    # Whole-sentence phonemes give natural weak forms ("a" = ɐ, not eɪ); espeak sometimes merges
    # words ("of the"), so fall back to per-word citation forms when the word count doesn't match.
    chunks = _espeak.phonemize([" ".join(words)], strip=True)[0].split()
    single = _espeak.phonemize(words, strip=True)
    bare = lambda s: s.replace("ˈ", "").replace("ˌ", "")
    ipas = []
    for ch in chunks:
        i = len(ipas)
        k = next((k for k in (3, 2) if i + k <= len(words) and bare("".join(single[i:i + k])) == bare(ch)), 1)
        ipas += single[i:i + k] if k > 1 else [ch]  # merged chunk like "ʌvðə": split back into words
    if len(ipas) != len(words):
        ipas = single
    return [{"text": w, "ipa": ipa, "phones": tokenize_ipa(ipa)} for w, ipa in zip(words, ipas)]


def emissions(wav):
    x = _proc(wav, sampling_rate=SR, return_tensors="pt").input_values.to(DEV)
    if DEV == "cuda":
        x = x.half()
    with torch.no_grad():
        logits = _model(x).logits[0].float()
    return torch.log_softmax(logits, -1).cpu().numpy()


def ctc_align(logp, tokens):
    """Viterbi CTC forced alignment. Returns per-token (first_frame, last_frame)."""
    T, L = len(logp), len(tokens)
    S = 2 * L + 1
    if T < L:
        raise ValueError("Recording too short for this sentence.")
    ext = np.array([BLANK if s % 2 == 0 else tokens[s // 2] for s in range(S)])
    skip_ok = np.zeros(S, bool)
    skip_ok[2:] = (ext[2:] != BLANK) & (ext[2:] != ext[:-2])
    NEG = -1e30
    dp = np.full(S, NEG)
    dp[0], dp[1] = logp[0, ext[0]], logp[0, ext[1]]
    bp = np.zeros((T, S), np.int8)
    for t in range(1, T):
        c1 = np.concatenate(([NEG], dp[:-1]))
        c2 = np.concatenate(([NEG, NEG], dp[:-2]))
        c2[~skip_ok] = NEG
        stack = np.stack([dp, c1, c2])
        bp[t] = stack.argmax(0)
        dp = stack.max(0) + logp[t, ext]
    s = S - 1 if dp[S - 1] >= dp[S - 2] else S - 2
    states = np.zeros(T, int)
    for t in range(T - 1, -1, -1):
        states[t] = s
        s -= int(bp[t, s])  # int8 minus a long text's state index overflows
    spans = [[None, None] for _ in range(L)]
    for t, s in enumerate(states):
        if s % 2:
            k = s // 2
            spans[k][0] = t if spans[k][0] is None else spans[k][0]
            spans[k][1] = t
    return spans


def greedy_decode(logp):
    ids = logp.argmax(1)
    out, prev = [], None
    for i in ids:
        if i != prev and i != BLANK:
            tok = ID2TOK[int(i)]
            out.extend(split_english(tok) or [tok] if tok not in ENGLISH else [tok])
        prev = i
    return out


def sub_cost(t, h):
    if t == h:
        return 0
    if (t, h) in OK_VARIANTS:
        return 0.4
    return 1 if is_vowel(t) == is_vowel(h) else 1.2  # prefer vowel<->vowel, consonant<->consonant pairings


def edit_align(target, heard):
    """Levenshtein alignment. Returns per-target heard phone (None = deleted) and insertions[i] (before target i)."""
    n, m = len(target), len(heard)
    D = np.zeros((n + 1, m + 1))
    D[:, 0], D[0, :] = np.arange(n + 1), np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sub = sub_cost(target[i - 1], heard[j - 1])
            D[i, j] = min(D[i - 1, j - 1] + sub, D[i - 1, j] + 1, D[i, j - 1] + 1)
    res, ins = [None] * n, [[] for _ in range(n + 1)]
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            sub = sub_cost(target[i - 1], heard[j - 1])
            if D[i, j] == D[i - 1, j - 1] + sub:
                res[i - 1] = heard[j - 1]
                i, j = i - 1, j - 1
                continue
        if i > 0 and D[i, j] == D[i - 1, j] + 1:
            i -= 1
            continue
        ins[i].append(heard[j - 1])
        j -= 1
    return res, ins


def pitch_semitones(wav):
    p = parselmouth.Sound(wav, SR).to_pitch(time_step=0.01, pitch_floor=70, pitch_ceiling=450)
    f0 = p.selected_array["frequency"]
    t = p.xs()
    voiced = f0 > 0
    if voiced.sum() < 5:
        return t, np.full_like(f0, np.nan)
    st = np.full_like(f0, np.nan)
    st[voiced] = 12 * np.log2(f0[voiced] / np.median(f0[voiced]))
    # drop octave jumps / creak: points far from a 7-frame running median
    pad = np.pad(st, 3, constant_values=np.nan)
    med = np.array([np.nanmedian(pad[i:i + 7]) if not np.all(np.isnan(pad[i:i + 7])) else np.nan for i in range(len(st))])
    st[np.abs(st - med) > 4] = np.nan
    return t, st


def clean_audio(wav):
    """Trim leading/trailing silence and normalize loudness. Returns (wav, quality flags)."""
    peak = float(np.abs(wav).max())
    clipped = float(np.mean(np.abs(wav) >= 0.99)) > 0.001
    hop = int(0.02 * SR)
    rms = np.sqrt(np.convolve(wav ** 2, np.ones(hop) / hop, mode="same"))[::hop]
    speech = np.nonzero(rms > max(rms.max() * 0.06, 0.003))[0]  # ~ -24 dB below the loudest part
    if len(speech):
        # keep exactly 0.15 s before and 0.2 s after speech (zero-padded if the take started/ended abruptly),
        # so every take gives the model the same context however early you started talking
        a, b = speech[0] * hop - int(0.15 * SR), (speech[-1] + 1) * hop + int(0.2 * SR)
        wav = np.concatenate([np.zeros(max(-a, 0), np.float32), wav[max(a, 0):b], np.zeros(max(b - len(wav), 0), np.float32)])
    level_db = 20 * np.log10(np.sqrt(np.mean(wav ** 2)) + 1e-9)
    # aim for RMS -20 dBFS, but never push peaks past 0.95 (scaling must not create clipping)
    gain = min(0.1 / (np.sqrt(np.mean(wav ** 2)) + 1e-9), 0.95 / (np.abs(wav).max() + 1e-9))
    wav = (wav * gain).astype(np.float32)
    return wav, {"clipped": clipped, "too_quiet": peak < 0.05, "level_db": round(float(level_db), 1)}


def segment_audio(wav, words, spans):
    """Phone start = first CTC frame; phone end = next phone start. Adds per-phone duration/energy."""
    flat = [ph for w in words for ph in w["phones"]]
    starts = [sp[0] * FRAME for sp in spans]
    ends = starts[1:] + [min(spans[-1][1] * FRAME + 0.12, len(wav) / SR)]
    for ph, s, e in zip(flat, starts, ends):
        seg = wav[int(s * SR):max(int(e * SR), int(s * SR) + 1)]
        ph["start"], ph["end"] = s, e
        ph["energy"] = float(np.sqrt(np.mean(seg ** 2)) + 1e-9)


def analyze_audio(wav, text):
    with LOCK:
        return _analyze_audio(wav, text)


def _analyze_audio(wav, text):
    """Align audio to the target text. Used for both the learner and the TTS reference."""
    words = [{**w, "phones": [{"p": p, "stress": s} for p, s in w["phones"]]} for w in target_words(text)]
    tokens = [VOCAB[ph["p"]] for w in words for ph in w["phones"]]
    logp = emissions(wav)
    spans = ctc_align(logp, tokens)
    segment_audio(wav, words, spans)
    probs = np.exp(logp)
    probs[:, BLANK] = 0
    probs /= probs.sum(1, keepdims=True) + 1e-9
    flat = [ph for w in words for ph in w["phones"]]
    raw = np.exp(logp)
    for ph, (a, b) in zip(flat, spans):
        seg = probs[a:b + 1]
        own = seg[:, ALT[ph["p"]]].sum(1)
        ph["gop"] = float(own.mean())
        # peak: how strongly the sound shows up at all (blank included) - weak/unreleased finals score low
        ph["peak"] = float(raw[a:b + 1][:, ALT[ph["p"]]].sum(1).max())
        # rival: share of the classic confusable sound (l vs r, th vs t, ee vs i...) at the same moment
        ph["rival"], ph["rival_p"] = 0.0, None
        for c in CONFUSE.get(ph["p"], ()):
            share = float((seg[:, VOCAB[c]] / (own + seg[:, VOCAB[c]] + 1e-9)).max())
            if share > ph["rival"]:
                ph["rival"], ph["rival_p"] = share, c
    t, st = pitch_semitones(wav)
    for ph in flat:
        m = (t >= ph["start"]) & (t < ph["end"]) & ~np.isnan(st)
        ph["pitch"] = float(st[m].mean()) if m.any() else np.nan
    heard, ins = edit_align([ph["p"] for ph in flat], greedy_decode(logp))
    for ph, h in zip(flat, heard):
        ph["heard"] = h
    k = 0
    for w in words:
        # only inserted vowels (cluster-breaking epenthesis); stray consonants are mostly decoder noise
        w["inserted"] = [x for i in range(k + 1, k + len(w["phones"])) for x in ins[i] if is_vowel(x)]
        k += len(w["phones"])
    return {"words": words, "pitch_t": t, "pitch_st": st}


def connected_speech(words):
    notes = []
    for a, b in zip(words, words[1:]):
        if not a["phones"] or not b["phones"]:
            continue
        last, first = a["phones"][-1], b["phones"][0]
        pair = f"{a['text']} {b['text']}"
        before = a["phones"][-2]["p"] if len(a["phones"]) > 1 else ""
        if last["p"] in ("t", "d") and before and (is_vowel(before) or before == "ɹ") and is_vowel(first["p"]):
            last["flap_ok"] = True
            notes.append({"kind": "Flap T", "words": pair,
                          "note": f"In '{pair}' the {last['p']} sits between vowels, so Americans say it as a quick soft tap, like a fast 'd' (sounds like '{a['text'][:-1]}d-{b['text']}')."})
        elif not is_vowel(last["p"]) and is_vowel(first["p"]):
            notes.append({"kind": "Linking", "words": pair,
                          "note": f"Join '{pair}' into one word: move the final '{last['p']}' onto the start of '{b['text']}', no pause or glottal stop between them."})
        if last["p"] in ("t", "d") and before and not is_vowel(before) and not is_vowel(first["p"]):
            last["optional"] = True
            notes.append({"kind": "Elision", "words": pair,
                          "note": f"In '{pair}' the final {last['p']} is squeezed between consonants, so natives usually drop it. Dropping it here is fine."})
    for w in words:
        if any(ph["p"] == "ɾ" for ph in w["phones"]):
            notes.append({"kind": "Flap T", "words": w["text"],
                          "note": f"The t/d in '{w['text']}' is a quick tap in American English, almost like a fast 'd'."})
    return notes


def syllables(phones):
    """Split a word's phones into syllables around vowels (one consonant goes to the next onset)."""
    vidx = [i for i, ph in enumerate(phones) if is_vowel(ph["p"])]
    if not vidx:
        return [list(range(len(phones)))]
    cuts = [0] + [max(vidx[k] - 1, vidx[k - 1] + 1) for k in range(1, len(vidx))] + [len(phones)]
    return [list(range(cuts[k], cuts[k + 1])) for k in range(len(vidx))]


RANK = {"green": 0, "yellow": 1, "red": 2}


def worst(statuses):
    return max(statuses, key=RANK.get, default="green")


def zscore(x):
    x = np.asarray(x, float)
    x = np.where(np.isnan(x), np.nanmean(x) if not np.all(np.isnan(x)) else 0, x)
    return (x - x.mean()) / (x.std() + 1e-9)


def grade(user, ref, text):
    words, rwords = user["words"], ref["words"]
    connected = connected_speech(words)
    issues = []
    for w, rw in zip(words, rwords):
        w["notes"] = []
        for i, ph in enumerate(w["phones"]):
            p, h = ph["p"], ph["heard"]
            final = i == len(w["phones"]) - 1 and not is_vowel(p)
            leaning = ph["rival"] >= (0.4 if p == "ɪ" else RIVAL_YELLOW) and not (p == "z" and final)  # final z is often half-devoiced natively
            if h == p or (p, h) in OK_VARIANTS or (h in ("t", "d", "ɾ") and ph.get("flap_ok")):
                # recognized, but strict mode wants it clean: unclear, or drifting toward its confusable partner = yellow
                ph["status"] = "green" if ph["gop"] >= G_OK and not leaning else "yellow"
            elif h is None and (ph.get("optional") or p in ("ə", "ɐ", "ᵻ")):  # weak vowels often vanish in native speech
                ph["status"] = "green"
            else:
                # wrong sound or dropped. If the aligner still found clear evidence of the target, the free decode
                # probably slipped (it does on native audio too), so call it "unclear" instead of wrong.
                # Never forgive the Thai-speaker habits themselves: a dropped final consonant or a classic swap.
                habit = (h is None and final) or h in CONFUSE.get(p, ())
                ph["status"] = "yellow" if ph["gop"] >= SLIP_GOP and not habit else "red"
            ph["leaning"] = ph["rival_p"] if ph["status"] == "yellow" and leaning else None
            if ph["leaning"]:
                ph["tip"] = f"Close, but it drifted toward /{ph['rival_p']}/. " + tip_for(p, ph["rival_p"])
                issues.append(f"/{p}/ leaning /{ph['rival_p']}/")
            elif ph["status"] != "green":
                ph["tip"] = tip_for(p, h if h != p else p)
                issues.append(f"/{p}/→{'dropped' if h is None else '/' + h + '/'}" if h != p else f"/{p}/ unclear")
        if w["inserted"]:
            w["notes"].append(f"Extra sound(s) /{' '.join(w['inserted'])}/ inserted inside the word. Don't add a vowel between consonants: glide straight from one to the next.")
            issues.append(f"extra sound in '{w['text']}'")
        # stress + syllable timing (approximate)
        syl = syllables(w["phones"])
        w["syllables"] = []
        nuclei = []
        for idx in syl:
            v = next((i for i in idx if is_vowel(w["phones"][i]["p"])), idx[0])
            nuclei.append(v)
            w["syllables"].append({"ipa": "".join(w["phones"][i]["p"] for i in idx),
                                   "stressed": w["phones"][v]["stress"] == 1,
                                   "status": worst(w["phones"][i]["status"] for i in idx)})
        w["stress_ok"] = None
        if len(syl) >= 2 and any(s["stressed"] for s in w["syllables"]):
            ph = w["phones"]
            # cap durations (pauses inflate them) and discount sentence-final lengthening
            dur = [min(ph[v]["end"] - ph[v]["start"], 0.25) for v in nuclei]
            if w is words[-1]:
                dur[-1] *= 0.7
            # pitch weighted lower: the pitch peak often lands just before/after the stressed vowel
            prom = zscore(dur) + zscore([ph[v]["energy"] for v in nuclei]) + 0.5 * zscore([ph[v]["pitch"] for v in nuclei])
            target = next(k for k, s in enumerate(w["syllables"]) if s["stressed"])
            got = int(np.argmax(prom))
            spread = prom.max() - np.sort(prom)[-2]
            if got != target:
                w["stress_ok"] = False
                w["notes"].append(f"Stress misplaced: you stressed syllable {got + 1} ('{w['syllables'][got]['ipa']}'), but it should be syllable {target + 1} ('{w['syllables'][target]['ipa']}'). {FLAT_STRESS_TIP}")
                issues.append(f"stress in '{w['text']}'")
            elif spread < 0.5:
                w["stress_ok"] = False
                w["notes"].append(f"Stress too flat: syllable {target + 1} should stand out more. {FLAT_STRESS_TIP}")
                issues.append(f"flat stress in '{w['text']}'")
            else:
                w["stress_ok"] = True
            # syllable timing vs reference, relative to each utterance's length
            ut = words[-1]["phones"][-1]["end"] - words[0]["phones"][0]["start"]
            rt = rwords[-1]["phones"][-1]["end"] - rwords[0]["phones"][0]["start"]
            for k, idx in enumerate(syl):
                ud = sum(ph[i]["end"] - ph[i]["start"] for i in idx) / ut
                rd = sum(rw["phones"][i]["end"] - rw["phones"][i]["start"] for i in idx) / rt
                s = w["syllables"][k]
                if not s["stressed"] and ud > 1.6 * rd:
                    w["notes"].append(f"Syllable '{s['ipa']}' is too long. It is unstressed: make it short and weak.")
                if s["stressed"] and ud < 0.6 * rd:
                    w["notes"].append(f"Stressed syllable '{s['ipa']}' is rushed. Hold it longer.")
        if w["notes"] and all(p["status"] == "green" for p in w["phones"]):
            for s in w["syllables"]:
                s["status"] = worst([s["status"], "yellow"]) if (s["stressed"] or w["inserted"]) else s["status"]
        w["status"] = worst([s["status"] for s in w["syllables"]] + (["yellow"] if w["notes"] else []))
        w["ipa_target"] = "".join(("ˈ" if ph["stress"] == 1 else "") + ph["p"] for ph in w["phones"])
        w["ipa_heard"] = "".join("·" if ph["heard"] is None else ph["heard"] for ph in w["phones"])
        w["start"], w["end"] = max(w["phones"][0]["start"] - 0.05, 0), w["phones"][-1]["end"]
        w["ref_start"], w["ref_end"] = max(rw["phones"][0]["start"] - 0.05, 0), rw["phones"][-1]["end"]
    intonation = compare_pitch(user, ref)
    # Strict: scored per word, and one red word costs 1.5 words (yellow 0.75), so a few real errors can't hide among easy words.
    penalty = sum({"green": 0, "yellow": 0.75, "red": 1.5}[worst(p["status"] for p in w["phones"])] for w in words)
    pscore = max(0.0, 100 * (1 - penalty / max(len(words), 1)))
    sw = [w["stress_ok"] for w in words if w["stress_ok"] is not None]
    sscore = 100 * sum(sw) / len(sw) if sw else None
    scores = {"phonemes": round(pscore), "stress": None if sscore is None else round(sscore),
              "intonation": intonation["score"]}
    wts = {"phonemes": 0.7, "stress": 0.2, "intonation": 0.1}  # intonation scores swing a lot between takes
    got = {k: v for k, v in scores.items() if v is not None}
    avg = sum(wts[k] * v for k, v in got.items()) / sum(wts[k] for k in got)
    scores["overall"] = round(min(avg, scores["phonemes"]))  # good melody can't cover wrong sounds
    return {
        "scores": scores,
        "summary": summary(scores, issues, intonation),
        "words": [{k: w[k] for k in ("text", "status", "ipa_target", "ipa_heard", "syllables", "notes", "start", "end", "ref_start", "ref_end", "stress_ok")}
                  | {"phones": [{k: ph.get(k) for k in ("p", "heard", "status", "gop", "leaning", "tip", "stress")} for ph in w["phones"]]}
                  for w in words],
        "connected": connected,
        "pitch": intonation["curves"],
        "intonation_note": intonation["note"],
        "issues": issues,
    }


def compare_pitch(user, ref):
    """Warp the learner's time axis onto the reference using matching phone starts, then correlate."""
    ua = np.array([ph["start"] for w in user["words"] for ph in w["phones"]])
    ra = np.array([ph["start"] for w in ref["words"] for ph in w["phones"]])
    keep = np.r_[True, np.diff(ua) > 0] & np.r_[True, np.diff(ra) > 0]
    ua, ra = ua[keep], ra[keep]
    ut, ust = user["pitch_t"], user["pitch_st"]
    rt, rst = ref["pitch_t"], ref["pitch_st"]
    inside = (ut >= ua[0]) & (ut <= user["words"][-1]["phones"][-1]["end"])
    uwarp = np.interp(ut[inside], ua, ra, right=np.nan)
    ust = ust[inside]
    grid = rt[(rt >= ra[0]) & (rt <= ref["words"][-1]["phones"][-1]["end"])]
    r_on = np.interp(grid, rt, np.nan_to_num(rst, nan=np.nan))
    u_on = np.interp(grid, uwarp[~np.isnan(ust)], ust[~np.isnan(ust)]) if (~np.isnan(ust)).sum() > 5 else np.full_like(grid, np.nan)
    ok = ~np.isnan(r_on) & ~np.isnan(u_on)
    if ok.sum() < 10:
        return {"score": None, "note": "Too little voiced sound to compare intonation.", "curves": curves(rt, rst, uwarp, ust)}
    # Score on one pitch value per vowel (same vowels in both clips): far steadier than frame-by-frame.
    up = [ph["pitch"] for w in user["words"] for ph in w["phones"] if is_vowel(ph["p"])]
    rp = [ph["pitch"] for w in ref["words"] for ph in w["phones"] if is_vowel(ph["p"])]
    both = [(a, b) for a, b in zip(up, rp) if not (np.isnan(a) or np.isnan(b))]
    if len(both) >= 4:
        r = float(np.corrcoef(*zip(*both))[0, 1])
    else:
        r = float(np.corrcoef(r_on[ok], u_on[ok])[0, 1])
    r = 0.0 if np.isnan(r) else r
    score = round(max(r, 0) * 100)
    tail = grid >= grid[0] + 0.7 * (grid[-1] - grid[0])
    def slope(v):
        m = tail & ok
        return np.polyfit(grid[m], v[m], 1)[0] if m.sum() > 3 else 0.0
    rs, us = slope(r_on), slope(u_on)
    rng_r, rng_u = np.nanpercentile(r_on[ok], 90) - np.nanpercentile(r_on[ok], 10), np.nanpercentile(u_on[ok], 90) - np.nanpercentile(u_on[ok], 10)
    notes = []
    if np.sign(rs) != np.sign(us) and max(abs(rs), abs(us)) > 2:
        notes.append(f"Ending: the native voice {'rises' if rs > 0 else 'falls'} at the end, yours {'rises' if us > 0 else 'falls'}.")
    if rng_u < 0.6 * rng_r:
        notes.append(f"Your pitch is too flat: it moves about {rng_u:.0f} semitones, the reference about {rng_r:.0f}. Let your voice go higher on stressed words and drop at the end.")
    if r < 0.5:
        notes.append("Your melody doesn't follow the reference: compare the two curves and copy where it goes up and down.")
    return {"score": score, "note": " ".join(notes) or "Melody broadly matches the reference.", "curves": curves(rt, rst, uwarp, ust)}


def curves(rt, rst, ut, ust):
    clean = lambda a: [None if np.isnan(v) else round(float(v), 2) for v in a]
    return {"ref": {"t": clean(rt), "st": clean(rst)}, "user": {"t": clean(ut), "st": clean(ust)}}


def summary(scores, issues, inton):
    from collections import Counter
    top = Counter(issues).most_common(5)
    s = f"Overall {scores['overall']}/100. "
    if top:
        s += "Biggest problems: " + ", ".join(f"{k} ({n}×)" if n > 1 else k for k, n in top) + ". "
    else:
        s += "No phoneme errors detected. "
    if inton["score"] is not None and inton["score"] < 70:
        s += inton["note"]
    return s.strip()
