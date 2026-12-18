"""Self-check for the training logic (no model needed): review schedule, target marking, swaps, ear pairs.
Run: .venv\\Scripts\\python test_training.py"""
import tempfile
from pathlib import Path

import ear
import gen
import stats

stats.DB = Path(tempfile.mkdtemp()) / "t.db"
DAY = 86400
t = 1_800_000_000

# review: 1 -> 3 -> 7 -> 14 -> 30 -> 30 on passes made when due; a miss goes back to 1 day
assert stats.review_update("x", "TH", True, t) == 1
assert stats.review_update("x", "TH", True, t + 60) is None  # not due yet: schedule unchanged
days = [stats.review_update("x", "TH", True, t := t + d * DAY) for d in (1, 3, 7, 14, 30)]
assert days == [3, 7, 14, 30, 30], days
assert stats.review_update("x", "TH", False, t + 5) == 1
assert [r["text"] for r in stats.review_due(t + 2 * DAY)] == ["x"] and stats.review_due(t) == []

# targets: group membership, position-defined groups, single phone
assert stats.is_target("L / R", ["l", "aɪ", "t"], 0) and not stats.is_target("L / R", ["l", "aɪ", "t"], 2)
assert stats.is_target("Final consonants", ["l", "aɪ", "t"], 2) and not stats.is_target("Final consonants", ["l", "aɪ", "t"], 0)
assert stats.is_target("θ", ["θ", "ɪ", "ŋ", "k"], 0)

# swaps keep a/an right and only swap word-bank words
s = gen.swaps("Laura left a lovely lamp on the table.", "L / R", n=50)
assert s and all(x["text"] != "Laura left a lovely lamp on the table." for x in s)
assert not any(" a a" in x["text"].lower() or " a o" in x["text"] or " a u" in x["text"] for x in s), s
assert gen.swaps("I think three things are free.", "TH") == []

# ear: every group has pairs, focus maps to a group
assert ear.group_for("ɹ") == "L / R" and ear.group_for("TH") == "TH" and ear.group_for("") is None
it = ear.pick("V / W")
assert it["played"] in it["options"]
print("ALL PASS")
