"""Re-grade every saved attempt with the current scoring, to tune thresholds on real data.
Usage: .venv\\Scripts\\python calibrate.py   (prints per-sentence score spread and posterior stats)"""
import statistics as st
from collections import defaultdict

import numpy as np

import analyze
import app
import stats

with stats.conn() as c:
    pairs = [(app.AUDIO / r["user_audio"].split("/")[-1], r["text"]) for r in c.execute("SELECT text, user_audio FROM attempts")]
pairs = [(f, t) for f, t in pairs if f.exists()]

cls = lambda p, last: "vowel" if analyze.is_vowel(p) else ("final" if last else "consonant")
user_gop, by_text, statuses = defaultdict(list), defaultdict(list), defaultdict(int)
user_rival, ref_rival, ref_gop = defaultdict(list), defaultdict(list), defaultdict(list)
for f, text in pairs:
    _, ref = app.reference(text)
    try:
        u = analyze.analyze_audio(analyze.clean_audio(app.load16k(f))[0], text)
        g = analyze.grade(u, ref, text)
    except Exception as e:
        print("skip", f.name, e)
        continue
    by_text[text].append(g["scores"])
    for w in u["words"]:
        for i, p in enumerate(w["phones"]):
            statuses[p["status"]] += 1
            if p["heard"] == p["p"]:
                user_gop[cls(p["p"], i == len(w["phones"]) - 1)].append(p["gop"])
                if p["p"] in analyze.CONFUSE:
                    user_rival[p["p"]].append(p["rival"])

for text in by_text:
    _, ref = app.reference(text)
    for w in ref["words"]:
        for p in w["phones"]:
            ref_gop[cls(p["p"], p is w["phones"][-1])].append(p["gop"])
            if p["p"] in analyze.CONFUSE:
                ref_rival[p["p"]].append(p["rival"])

print(f"\n{len(pairs)} recordings. Phone statuses: {dict(statuses)}")
print("\nScore spread per sentence (mean ± sd of overall / phonemes / intonation):")
for text, sc in by_text.items():
    f = lambda k: [s[k] for s in sc if s[k] is not None]
    sd = lambda v: st.pstdev(v) if len(v) > 1 else 0
    print(f"  n={len(sc):2} overall {st.mean(f('overall')):5.1f}±{sd(f('overall')):4.1f}  phon {st.mean(f('phonemes')):5.1f}±{sd(f('phonemes')):4.1f}  inton {st.mean(f('intonation') or [0]):5.1f}±{sd(f('intonation')):4.1f}  {text}")
for k in ("vowel", "consonant", "final"):
    print(f"GOP {k:9} 5/10/25/50  native", np.percentile(ref_gop[k], [5, 10, 25, 50]).round(2), " you (recognized)", np.percentile(user_gop[k], [5, 10, 25, 50]).round(2))
for p in sorted(ref_rival, key=lambda p: -len(user_rival[p])):
    if len(user_rival[p]) >= 15:
        print(f"RIVAL {p:3} n={len(user_rival[p]):3}  native 90/95/max", np.percentile(ref_rival[p], [90, 95, 100]).round(2), " you 50/75/90", np.percentile(user_rival[p], [50, 75, 90]).round(2))
