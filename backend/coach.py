"""The 7-day coach: lesson content per focus and the plan built from the first reading."""
import json
from pathlib import Path

from stats import GROUPS

PLAN_FILE = Path(__file__).parent / "data" / "plan.json"

# focus -> title, why it matters, how to do it, words, sentences
LESSONS = {
    "Melody": ("Use your whole voice", "Americans move their pitch a lot. A flat voice sounds quiet and unsure.",
               "Take a low breath. Say the important word higher, louder and longer, then drop low at the end. It should feel too much.",
               [], ["I really love it.", "That is so good!", "No, I did not say that.", "Are you coming with us?", "We can start right now."]),
    "Final consonants": ("Finish your words", "Thai keeps last sounds closed and silent. English listeners need to hear them.",
                         "Close the sound, then let it go with a tiny release: ba-g, ni-ght. Don't add a vowel after it.",
                         ["bag", "good", "cab", "bike", "leave"], ["I left my bag in the cab.", "The dog had a good nap.", "Give me five big red bags."]),
    "Consonant clusters": ("Keep consonants together", "Thai habits drop one sound or add a vowel between them.",
                           "Glide from the first consonant straight into the next with no 'uh' between: s-top, not suh-top.",
                           ["stop", "green", "tree", "desks", "spring"], ["Please stop at the green street.", "She asked for the best desks.", "Fly the flag above the grass."]),
    "TH": ("The TH sound", "Saying 't', 'd' or 's' instead is one of the clearest signs of an accent.",
           "Put the tip of your tongue lightly between your teeth and blow. Add your voice for 'this' and 'that'.",
           ["think", "three", "this", "mouth", "other"], ["I think three things are free.", "This is the other brother.", "Thank you for the thought."]),
    "L / R": ("L and R", "Mixing them changes the word: light and right.",
              "L: tongue tip touches just behind your top teeth. R: tongue pulls back and touches nothing, lips slightly round.",
              ["light", "right", "really", "glass", "grass"], ["The red light is on the right.", "Laura really likes rice.", "Please collect the correct letter."]),
    "V / W": ("V and W", "'Very' often comes out as 'wery'.",
              "V: top teeth rest on your lower lip and buzz. W: round your lips like a kiss, teeth don't touch.",
              ["very", "vest", "west", "wine", "vine"], ["We visit a very wet village.", "Victor wants a warm vest.", "We love the view."]),
    "S / Z / SH / CH": ("S, Z, SH and CH", "Ending sounds like 's' and 'z' carry plurals and tense, and 'sh' is not 's'.",
                        "S: thin hiss. Z: same, with your voice buzzing. SH: round your lips. CH: start with a 't' and release into SH.",
                        ["she", "cheese", "watch", "shop", "rise"], ["She sells sea shells by the shore.", "He always uses his eyes and ears.", "Which cheese did she choose?"]),
    "Long vs short vowels": ("Long and short vowels", "'Sheep' and 'ship' must sound different.",
                             "Long 'ee': smile and hold it. Short 'i': relax your mouth and keep it quick.",
                             ["sheep", "ship", "seat", "sit", "pool"], ["Please sit in this seat.", "These ships are cheap.", "Fill it until you feel it."]),
    "Open vowels (a / e / u)": ("A, E and U", "Thai vowels sit in different places from 'cat', 'bed' and 'cup'.",
                                "'cat': open wide and smile. 'bed': half open. 'cup': relaxed and short, in the middle of the mouth.",
                                ["cat", "cut", "bed", "man", "cup"], ["The black cat sat on the mat.", "My friend left ten red pens.", "My mother loves hot coffee."]),
}
assert set(LESSONS) - {"Melody"} == set(GROUPS)


def lesson(focus):
    title, why, how, words, sentences = LESSONS[focus]
    return {"focus": focus, "title": title, "why": why, "how": how, "words": words, "sentences": sentences}


def build(weak, flat, stats_weak=()):
    """Days 2-6: melody first if the voice was flat, then this reading's weak groups, then older weak spots."""
    order = (["Melody"] if flat else []) + list(weak) + list(stats_weak) + list(LESSONS)
    return list(dict.fromkeys(f for f in order if f in LESSONS))[:5]


def load():
    return json.loads(PLAN_FILE.read_text(encoding="utf-8")) if PLAN_FILE.exists() else None


def save(plan):
    PLAN_FILE.parent.mkdir(exist_ok=True)
    PLAN_FILE.write_text(json.dumps(plan), encoding="utf-8")


def d_done(plan):
    return plan["days"][0]["score"] is not None and any(d["score"] is not None for d in plan["days"][1:])


def finish(day, score, move=None, weak=(), flat=False, stats_weak=()):
    """Record a finished day. Day 1 (the first reading) creates the plan."""
    plan = load()
    if not plan or (day == 1 and all(d["score"] is None for d in plan["days"][1:])):
        focuses = ["Check"] + build(weak, flat, stats_weak) + ["Check"]
        plan = {"days": [{"day": i + 1, "focus": f, "score": None, "move": None} for i, f in enumerate(focuses)]}
    if day == 1 and d_done(plan):
        return plan  # redoing the first reading must not wipe the week or its starting point
    d = plan["days"][day - 1]
    d["score"], d["move"] = score, move
    save(plan)
    return plan
