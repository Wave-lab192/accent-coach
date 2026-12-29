from pathlib import Path

import app

app.EL_KEY_FILE = Path("no_key")  # local Piper voice: no ElevenLabs credits spent
w = app.guide("I really love it, don't you?")["words"]
assert [x["text"] for x in w] == ["I", "really", "love", "it,", "don't", "you?"], w
assert [x["stress"] for x in w] == [False, True, True, False, False, False], w
assert all(not x["line"] or 6 <= len(x["line"]) <= 12 for x in w) and w[1]["line"], w
assert all(0 <= v <= 1 for x in w for v in x["line"]), w
assert app.guide("Really.")["words"][0]["stress"] is False
print("ALL PASS")
