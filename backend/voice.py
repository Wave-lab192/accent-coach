"""Rough voice-quality reading (airy / raspy / weak / flat) from one recording, using Praat.
These are screening heuristics, not a medical measure: room noise and the mic affect them."""
import numpy as np
import parselmouth
from parselmouth.praat import call

import analyze

SR = 16000


def measure(wav):
    """Raw numbers over the voiced parts only. None if there is too little voice to judge."""
    snd = parselmouth.Sound(wav.astype(np.float64), SR)
    pitch = snd.to_pitch(time_step=0.01, pitch_floor=70, pitch_ceiling=450)
    f0 = pitch.selected_array["frequency"]
    voiced = f0 > 0
    if voiced.sum() < 100:  # under 1 s of voice
        return None
    hop = int(0.01 * SR)
    frames = [wav[max(int((t - 0.005) * SR), 0):int((t - 0.005) * SR) + hop] for t in pitch.xs()[voiced]]
    v = parselmouth.Sound(np.concatenate(frames).astype(np.float64), SR)
    cepstrum = call(v, "To PowerCepstrogram", 60, 0.002, 5000, 50)
    cpps = call(cepstrum, "Get CPPS", False, 0.02, 0.0005, 60, 330, 0.05, "parabolic", 0.001, 0.05,
                "Exponential decay", "Robust")
    points = call(snd, "To PointProcess (periodic, cc)", 70, 450)
    harm = snd.to_harmonicity_cc(time_step=0.01, minimum_pitch=70).values
    st = 12 * np.log2(f0[voiced] / np.median(f0[voiced]))
    return {
        "cpps": float(cpps),
        "hnr": float(harm[harm > -100].mean()),
        "jitter": 100 * call(points, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3),
        "shimmer": 100 * call([snd, points], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6),
        "range_st": float(np.percentile(st, 90) - np.percentile(st, 10)),
    }


# Cut-offs set from 25+ saved takes and the native TTS voice; shortcut: heuristics, revisit with more recordings.
def report(wav, ref_wav):
    """Findings in plain words, plus the raw numbers next to the native voice reading the same text."""
    you, native = measure(wav), measure(ref_wav)
    if not you:
        return None
    notes = []
    if you["cpps"] < 11:
        notes.append(("Airy", "A lot of breath is leaking into your voice. Put a hand on your throat and hum 'mmm' until you feel a firm buzz, then start the sentence from that hum."))
    if you["jitter"] > 2.8 or you["shimmer"] > 11:
        notes.append(("Raspy / unsteady", "Your voice wobbles or crackles. Take a breath low in your belly before each sentence and stop for a new one before you run out. If your voice is hoarse even when you're not practicing, for more than 3 weeks, see an ENT doctor."))
    if you["range_st"] < 8:
        notes.append(("Flat", "Your pitch hardly moves, which sounds quiet and unsure. Jump clearly higher and longer on the important word, and drop low at the end of a statement."))
    return {"notes": [{"name": n, "tip": t} for n, t in notes],
            "you": {k: round(v, 1) for k, v in you.items()},
            "native": {k: round(v, 1) for k, v in native.items()} if native else None}


def pitch_range(wav):
    """Pitch movement in semitones, also for short lines. None under 0.3 s of voice. Loudness doesn't change it."""
    _, st = analyze.pitch_semitones(wav)
    st = st[~np.isnan(st)]
    return float(np.percentile(st, 90) - np.percentile(st, 10)) if len(st) >= 30 else None
