"""Check the stress detector can say "wrong": espeak-ng speaks words with stress moved to the first syllable."""
import subprocess

import analyze
import app

ESPEAK = r"C:\Program Files\eSpeak NG\espeak-ng.exe"
TEXT = "The photographer has a computer and a banana."
SPOKEN = {
    "right": TEXT,
    "wrong": "The [[f'@t0gr@f3]] has a [[k'0mpju:t3]] and a [[b'anan@]].",
}
WORDS = ("photographer", "computer", "banana")

res = {}
for label, spoken in SPOKEN.items():
    path = app.AUDIO / f"stress_{label}.wav"
    subprocess.run([ESPEAK, "-v", "en-us", "-s", "140", "-w", str(path), spoken], check=True)
    ref_path = app.AUDIO / "stress_ref.wav"
    subprocess.run([ESPEAK, "-v", "en-us", "-s", "140", "-w", str(ref_path), TEXT], check=True)
    ref = analyze.analyze_audio(app.load16k(ref_path), TEXT)
    g = analyze.grade(analyze.analyze_audio(app.load16k(path), TEXT), ref, TEXT)
    res[label] = {w["text"]: w["stress_ok"] for w in g["words"] if w["text"] in WORDS}
    print(label, res[label], "stress score", g["scores"]["stress"])

ok = all(res["right"].values()) and sum(v is False for v in res["wrong"].values()) >= 2
print("PASS" if ok else "FAIL")
