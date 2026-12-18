"""SQLite attempt history + per-sound stats, grouped into Thai-speaker problem areas."""
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

DB = Path(__file__).parent / "data" / "coach.db"

GROUPS = {  # display name -> target phones (None = defined by position)
    "L / R": {"l", "ɹ"},
    "TH": {"θ", "ð"},
    "V / W": {"v", "w"},
    "S / Z / SH / CH": {"s", "z", "ʃ", "ʒ", "tʃ", "dʒ"},
    "Long vs short vowels": {"iː", "ɪ", "uː", "ʊ"},
    "Open vowels (a / e / u)": {"æ", "ɛ", "ʌ", "ɑː"},
    "Final consonants": None,
    "Consonant clusters": None,
}
VOWELS = set("aeiouɪʊɛæɑɔʌəɚɜɐᵻɒ")


def is_vowel(p):
    return p[0] in VOWELS


def position(phones, i):
    """start / middle / end of the word, or cluster when a consonant touches another consonant."""
    p = phones[i]
    if not is_vowel(p) and any(0 <= j < len(phones) and not is_vowel(phones[j]) for j in (i - 1, i + 1)):
        return "cluster"
    return "start" if i == 0 else "end" if i == len(phones) - 1 else "middle"


def groups_of(target, pos):
    out = [g for g, ph in GROUPS.items() if ph and target in ph]
    if not is_vowel(target) and pos == "end":
        out.append("Final consonants")
    if pos == "cluster":
        out.append("Consonant clusters")
    return out or ["Other"]


@contextmanager
def conn():
    """Open, commit on success, always close (an unclosed handle keeps the DB file locked on Windows)."""
    DB.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        with c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, time TEXT, mode TEXT, text TEXT,
                    overall INT, phonemes INT, stress INT, intonation INT, focus TEXT, missed TEXT, user_audio TEXT);
                CREATE TABLE IF NOT EXISTS sounds (id INTEGER PRIMARY KEY, attempt_id INT, time TEXT, word TEXT,
                    target TEXT, heard TEXT, result TEXT, position TEXT, grp TEXT, status TEXT);
                CREATE TABLE IF NOT EXISTS ear (id INTEGER PRIMARY KEY, time TEXT, pair TEXT, grp TEXT,
                    played TEXT, picked TEXT, correct INT);
                CREATE TABLE IF NOT EXISTS review (text TEXT PRIMARY KEY, focus TEXT, step INT, due TEXT, last TEXT);
            """)
            yield c
    finally:
        c.close()


def save_attempt(result, mode="preset", focus="", when=None):
    """Store one graded attempt. Returns (attempt row, sound rows) as dicts for the Sheets sync."""
    when = when or time.strftime("%Y-%m-%d %H:%M:%S")
    sounds, missed = [], []
    for w in result["words"]:
        ps = [p["p"] for p in w["phones"]]
        for i, p in enumerate(w["phones"]):
            pos = position(ps, i)
            res = {"green": "correct", "yellow": "weak"}.get(p["status"]) or ("dropped" if p["heard"] is None else "swapped")
            heard = f"leaning {p['leaning']}" if p.get("leaning") else p["heard"] or ""
            sounds.append({"time": when, "word": w["text"], "target": p["p"], "heard": heard, "result": res,
                           "position": pos, "group": groups_of(p["p"], pos)[0], "status": p["status"]})
            if res == "swapped":
                missed.append(f"{p['p']}→{p['heard']} in \"{w['text']}\"")
            elif res == "dropped":
                missed.append(f"{p['p']} dropped in \"{w['text']}\"")
            elif res == "weak":
                missed.append(f"{p['p']} {heard or 'unclear'} in \"{w['text']}\"")
    s = result["scores"]
    row = {"time": when, "mode": mode, "text": result["text"], "overall": s["overall"], "phonemes": s["phonemes"],
           "stress": s["stress"], "intonation": s["intonation"], "focus": focus, "missed": "; ".join(missed)}
    with conn() as c:
        aid = c.execute("INSERT INTO attempts (time, mode, text, overall, phonemes, stress, intonation, focus, missed, user_audio)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?)", (*row.values(), result.get("user_audio", ""))).lastrowid
        c.executemany("INSERT INTO sounds (attempt_id, time, word, target, heard, result, position, grp, status) VALUES (?,?,?,?,?,?,?,?,?)",
                      [(aid, *x.values()) for x in sounds])
    row["attempt_id"] = aid
    for x in sounds:
        x["attempt_id"] = aid
    return row, sounds


def history(limit=30):
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM attempts ORDER BY id DESC LIMIT ?", (limit,))]


SCORE = {"correct": 1.0, "weak": 0.5, "swapped": 0.0, "dropped": 0.0}
RECENT = 60  # accuracy uses each group's most recent N sounds, so improvement shows up


def summary():
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT time, word, target, heard, result, position FROM sounds ORDER BY id")]
        att = [dict(r) for r in c.execute("SELECT time, overall FROM attempts ORDER BY id")]
    size = max(5, -(-len(att) // 12))  # overall trend in up to 12 chunks of attempts
    daily = [{"day": f"{a[0]['time'][5:16]} → {a[-1]['time'][11:16]}", "overall": round(sum(x["overall"] for x in a) / len(a)), "n": len(a)}
             for a in (att[i:i + size] for i in range(0, len(att), size))]
    by_group, by_phone = defaultdict(list), defaultdict(list)
    for r in rows:
        for g in groups_of(r["target"], r["position"]):
            by_group[g].append(r)
        by_phone[r["target"]].append(r)

    def describe(name, rs):
        recent = rs[-RECENT:]
        mistakes = Counter(f"{r['target']}→{r['heard'] or 'dropped'}" for r in recent if r["result"] in ("swapped", "dropped"))
        words = Counter(r["word"].lower() for r in recent if r["result"] != "correct")
        # trend: up to 8 equal chunks of your tries in order (so it shows progress within one day too)
        size = max(10, -(-len(rs) // 8))
        chunks = [rs[i:i + size] for i in range(0, len(rs), size)]
        return {"name": name, "n": len(rs), "accuracy": round(100 * sum(SCORE[r["result"]] for r in recent) / len(recent)),
                "top_mistakes": [f"{k} ({v}×)" for k, v in mistakes.most_common(3)],
                "problem_words": [k for k, _ in words.most_common(5)],
                "trend": [{"day": f"{c[0]['time'][5:16]} → {c[-1]['time'][11:16]}", "accuracy": round(100 * sum(SCORE[r["result"]] for r in c) / len(c)), "n": len(c)} for c in chunks]}

    groups = sorted((describe(g, rs) for g, rs in by_group.items() if g != "Other"), key=lambda x: x["accuracy"])
    phones = sorted((describe(p, rs) for p, rs in by_phone.items() if len(rs) >= 5), key=lambda x: x["accuracy"])
    weakest = [g for g in groups if g["n"] >= 8][:3]
    return {"groups": groups, "phones": phones[:15], "weakest": weakest, "daily": daily}


def is_target(focus, phones, i):
    """Is phone i of a word one of the sounds this line is drilling? focus = a GROUPS name or one IPA phone."""
    if focus in GROUPS:
        return focus in groups_of(phones[i], position(phones, i))
    return phones[i] == focus


# ---- ear training (minimal pairs) ----

def save_ear(pair, group, played, picked, when=None):
    row = {"time": when or time.strftime("%Y-%m-%d %H:%M:%S"), "pair": pair, "played": played, "picked": picked,
           "correct": played == picked}
    with conn() as c:
        c.execute("INSERT INTO ear (time, pair, grp, played, picked, correct) VALUES (?,?,?,?,?,?)",
                  (row["time"], pair, group, played, picked, int(row["correct"])))
    return row


def ear_summary():
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT grp, pair, played, picked, correct FROM ear ORDER BY id")]
    by = defaultdict(list)
    for r in rows:
        by[r["grp"]].append(r)
    out = []
    for g, rs in by.items():
        recent = rs[-30:]
        misses = Counter(f"heard {r['played']} as {r['picked']}" for r in recent if not r["correct"])
        out.append({"name": g, "n": len(rs), "accuracy": round(100 * sum(r["correct"] for r in recent) / len(recent)),
                    "confusions": [f"{k} ({v}×)" for k, v in misses.most_common(3)]})
    return sorted(out, key=lambda x: x["accuracy"])


# ---- spaced repetition ----

INTERVALS = [1, 3, 7, 14, 30]  # days; a pass moves one step up, a miss goes back to the first step


def review_update(text, focus, passed, now=None):
    """Schedule the line's next review. Returns days until it is due again."""
    now = now or time.time()
    stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
    with conn() as c:
        row = c.execute("SELECT step, due FROM review WHERE text = ?", (text,)).fetchone()
        if row and passed and row["due"] > stamp(now):
            return None  # passed again before it was due: keep the schedule
        step = 0 if not row or not passed else min(row["step"] + 1, len(INTERVALS) - 1)
        c.execute("INSERT OR REPLACE INTO review (text, focus, step, due, last) VALUES (?,?,?,?,?)",
                  (text, focus, step, stamp(now + INTERVALS[step] * 86400), stamp(now)))
    return INTERVALS[step]


def review_due(now=None):
    now = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now or time.time()))
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT text, focus, step, due, last FROM review WHERE due <= ? ORDER BY due", (now,))]


def review_all():
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT text, focus, step, due, last FROM review ORDER BY due")]