"""Calibration check: native TTS should grade mostly green; TTS with Thai-style errors must be flagged."""
import wave
from pathlib import Path

import analyze
import app

CASES = [
    ("I think three things are free.", "I tink tree tings are free.", {"think": "θ", "three": "θ", "things": "θ"}),
    # "left my": dropping the t there is normal elision, so only bag/cab endings must be red.
    ("I left my bag in the cab.", "I lef my ba in the ca.", {"bag": "ɡ", "cab": "b"}),
    ("The red light is on the right.", "The led light is on the light.", {"red": "ɹ", "right": "ɹ"}),
    ("The photographer took a photograph of the photo.", "The photographer took a photograph of the photo.", {}),
]


def tts(text, name):
    path = Path(app.AUDIO) / name
    with wave.open(str(path), "wb") as wf:
        app.piper_voice().synthesize_wav(text, wf)
    return app.load16k(path)


fails = 0
for i, (target, said, expect) in enumerate(CASES):
    _, ref = app.reference(target)
    native = analyze.grade(analyze.analyze_audio(tts(target, f"st_native{i}.wav"), target), ref, target)
    bad = analyze.grade(analyze.analyze_audio(tts(said, f"st_bad{i}.wav"), target), ref, target)
    green = sum(p["status"] == "green" for w in native["words"] for p in w["phones"]) / sum(len(w["phones"]) for w in native["words"])
    print(f"\n{target}\n  native: {native['scores']}  green={green:.0%}  issues={native['issues']}")
    print(f"  errors: {bad['scores']}  issues={bad['issues']}")
    for w in bad["words"]:
        print(f"    {w['text']:8} {w['status']:6} /{w['ipa_target']}/ heard /{w['ipa_heard']}/ stress_ok={w['stress_ok']} {w['notes']}")
    if green < 0.85 or native["scores"]["overall"] < 85:
        fails += 1
        print("  FAIL: native clip not mostly green / overall < 85")
    if expect and bad["scores"]["overall"] >= 60:
        fails += 1
        print("  FAIL: error clip overall not in the red band (< 60)")
    for word, phone in expect.items():
        w = next(w for w in bad["words"] if w["text"].lower() == word)
        st = next(p["status"] for p in w["phones"] if p["p"] == phone)
        if st != "red":
            fails += 1
            print(f"  FAIL: /{phone}/ in '{word}' graded {st}, expected red")
print("\nALL PASS" if not fails else f"\n{fails} FAILURES")
