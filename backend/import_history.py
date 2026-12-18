"""One-time: re-grade recordings logged in the old history.csv and store them (with per-sound stats) in SQLite.
Run once: .venv\\Scripts\\python import_history.py"""
import csv
from datetime import datetime

import analyze
import app
import stats

with stats.conn() as c:
    if c.execute("SELECT count(*) FROM attempts").fetchone()[0]:
        raise SystemExit("Database already has attempts; not importing again.")

rows = list(csv.DictReader(open(app.HISTORY, encoding="utf-8")))
files = sorted(app.AUDIO.glob("user_*.wav"))
stamp = {f: datetime.fromtimestamp(int(f.stem[5:]) / 1000) for f in files}
done = 0
for r in rows:
    t = datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S")
    f = min(files, key=lambda f: abs((stamp[f] - t).total_seconds()))
    if abs((stamp[f] - t).total_seconds()) > 5:
        continue
    _, ref = app.reference(r["text"])
    try:
        result = analyze.grade(analyze.analyze_audio(analyze.clean_audio(app.load16k(f))[0], r["text"]), ref, r["text"])
    except ValueError:
        continue
    result |= {"text": r["text"], "user_audio": f"/audio/{f.name}"}
    stats.save_attempt(result, "preset", when=r["time"])
    done += 1
print(f"Imported {done} of {len(rows)} attempts.")
