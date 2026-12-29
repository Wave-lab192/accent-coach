import tempfile
from pathlib import Path
import coach
coach.PLAN_FILE = Path(tempfile.mkdtemp()) / "plan.json"
assert coach.load() is None
p = coach.finish(1, 60, 7.0, weak=["TH"], flat=True, stats_weak=["TH", "L / R"])
assert [d["focus"] for d in p["days"]] == ["Check", "Melody", "TH", "L / R", "Final consonants", "Consonant clusters", "Check"], p
assert coach.finish(2, 80)["days"][1]["score"] == 80 and coach.load()["days"][0]["score"] == 60
assert coach.finish(1, 10)["days"][0]["score"] == 60 and coach.load()["days"][1]["score"] == 80
print("ALL PASS")
