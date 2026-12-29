"""Custom practice lines: a word bank + sentence templates, filled to pack a target sound into the start,
middle and end of words (and clusters), then verified with the same phoneme pipeline the grader uses."""
import random

import analyze
from stats import GROUPS, position

OBJECTS = """lamp letter ladder ruler carrot lemon clock bottle apple pencil glass flower bread mirror feather
vase violin glove bag map cup book box gift ring string strap sheet peach boot fish shell shirt shoe watch
jacket plant fruit drink wheel ball bell belt cloth vest wagon brush razor blanket pillow wallet ribbon
umbrella thermometer necklace bracelet bicycle radio""".split()
SURFACES = "table floor chair desk shelf bed rug tray counter railing".split()
ROOMS = "kitchen library garage classroom hallway bathroom bedroom office".split()
ANIMAL_ADJS = "little large clever quiet wild young brown black small old hungry lazy friendly gray".split()
ANIMALS = "rabbits parrots wolves cats dogs birds frogs lizards ducks squirrels goats".split()
ADJS = """red little large real bright brown green black blue yellow round rough long clever lovely
old quiet thick thin wet warm wooden velvet heavy fresh cheap flat dark soft sharp strong small cold silver
purple leather plastic broken favorite""".split()
VERBS = [  # (past, base)
    ("rolled", "roll"), ("pulled", "pull"), ("pushed", "push"), ("carried", "carry"), ("cleaned", "clean"),
    ("filled", "fill"), ("dropped", "drop"), ("grabbed", "grab"), ("brought", "bring"), ("threw", "throw"),
    ("washed", "wash"), ("borrowed", "borrow"), ("painted", "paint"), ("fixed", "fix"), ("lifted", "lift"),
    ("dragged", "drag"), ("found", "find"), ("lost", "lose"), ("sold", "sell"), ("held", "hold"),
    ("kept", "keep"), ("packed", "pack"), ("checked", "check"), ("wrapped", "wrap"), ("returned", "return"),
    ("repaired", "repair"), ("rinsed", "rinse"), ("polished", "polish"), ("stretched", "stretch"),
]
NAMES = "Laura Larry Rachel Ruth Victor Walter Wendy Valerie Beth Theo Seth Gloria Clara Grace Frank Carl Ralph Sheila Charles Jill".split()
PLACES = "river hill road village bridge market garden park street field".split()
TIMES = "Thursday Friday month week year morning".split()

TEMPLATES = [
    "{name} {past} the {adj} {obj} near the {place}.",
    "Did {name} really {base} the {adj} {obj}?",
    "{name} {past} {name2}'s {adj} {obj} last {time}.",
    "The {adj} {obj} and the {adj2} {obj2} are on the {surface}.",
    "{name} left a {adj} {obj} on the {surface} in the {room}.",
    "Please {base} the {adj} {obj} before {name} gets back.",
    "My {obj} is {adj}, but her {obj2} is really {adj2}.",
    "Three {aadj} {animal} {verb3} across the {place} every {time}.",
]

_cache: dict[str, list[str]] = {}
_recent: list[str] = []


def _phones(words):
    """Per-word phone lists (cached)."""
    todo = [w for w in set(words) if w not in _cache]
    if todo:
        with analyze.LOCK:
            ipas = analyze._espeak.phonemize(todo, strip=True)
        for w, ipa in zip(todo, ipas):
            _cache[w] = [p for p, _ in analyze.tokenize_ipa(ipa)]
    return [_cache[w] for w in words]


def hits(phones, group):
    """Positions where a word's phones exercise the group: list of 'start'/'middle'/'end'/'cluster'."""
    out = []
    for i, p in enumerate(phones):
        pos = position(phones, i)
        target = GROUPS.get(group)
        if (target and p in target) or (group == "Final consonants" and pos == "end" and not analyze.is_vowel(p)) \
                or (group == "Consonant clusters" and pos == "cluster") or (group not in GROUPS and p == group):
            out.append(pos)
    return out


def _pick(pool, group, rng, weight=4):
    ph = _phones(pool)
    w = [1 + weight * len(hits(p, group)) for p in ph]
    return rng.choices(pool, weights=w)[0]


def _fill(template, group, rng):
    past, base = rng.choice(VERBS)
    slots = {
        "name": _pick(NAMES, group, rng), "name2": _pick(NAMES, group, rng), "obj": _pick(OBJECTS, group, rng),
        "obj2": _pick(OBJECTS, group, rng), "adj": _pick(ADJS, group, rng), "adj2": _pick(ADJS, group, rng),
        "place": _pick(PLACES, group, rng), "surface": _pick(SURFACES, group, rng), "room": _pick(ROOMS, group, rng),
        "animal": _pick(ANIMALS, group, rng), "aadj": _pick(ANIMAL_ADJS, group, rng), "time": _pick(TIMES, group, rng), "past": past, "base": base,
        "verb3": _pick(["ran", "crawled", "raced", "wandered", "strolled", "rushed", "walked"], group, rng),
    }
    if len({slots["name"], slots["name2"]}) < 2 or len({slots["obj"], slots["obj2"]}) < 2 or slots["adj"] == slots["adj2"]:
        return None
    if group in GROUPS or group in analyze.ENGLISH:  # bias the verb too
        verbs = [v for v in VERBS if hits(_phones([v[0]])[0] + _phones([v[1]])[0], group)] or VERBS
        slots["past"], slots["base"] = rng.choice(verbs)
    s = template.format(**slots)
    return s[0].upper() + s[1:]


def score(sentence, group):
    words = analyze.target_words(sentence)
    found = [(pos, w["text"]) for w in words for pos in hits([p for p, _ in w["phones"]], group)]
    positions = {p for p, _ in found}
    target = GROUPS.get(group) or {group}
    # pairs like L/R: reward both members appearing in one word or in neighbouring words
    both = 0
    if target and len(target) > 1:
        sets = [{p for p, _ in w["phones"]} & target for w in words]
        both = sum(len(a | b) > 1 for a, b in zip(sets, sets[1:] + [set()]))
    return len(found) + 2 * len(positions) + 2 * both, sorted(positions), len(found)


def generate(group, n_candidates=150, seed=None):
    """Best of n random template fills for this group (a GROUPS name or a single IPA phone)."""
    rng = random.Random(seed)
    best = None
    for _ in range(n_candidates):
        s = _fill(rng.choice(TEMPLATES), group, rng)
        if s is None or s in _recent:
            continue
        sc, positions, count = score(s, group)
        if best is None or sc > best[0]:
            best = (sc, s, positions, count)
    _recent[:] = (_recent + [best[1]])[-30:]
    return {"text": best[1], "group": group, "positions": best[2], "count": best[3]}


BANK = [OBJECTS, SURFACES, ROOMS, ANIMALS, ADJS, NAMES, PLACES, TIMES]


def swaps(text, group, n=4, rng=random):
    """Swap & Say: copies of the line with one word-bank word replaced by another from the same list,
    preferring words that also exercise the target sound. Empty if the line has no word-bank words."""
    words = text.split()
    out = []
    for i, raw in enumerate(words):
        core = raw.strip(".,?!")
        base = core[:-2] if core.endswith("'s") else core
        pool = next((b for b in BANK if base.lower() in (x.lower() for x in b)), None)
        if not pool:
            continue
        cands = [x for x in pool if x.lower() != base.lower()]
        if group:
            rng.shuffle(cands)
            cands.sort(key=lambda x: -len(hits(_phones([x])[0], group)))
        for new in cands[:2]:
            new = new[0].upper() + new[1:] if base[0].isupper() else new
            w = words.copy()
            w[i] = raw.replace(base, new, 1)
            if i and w[i - 1].lower() in ("a", "an"):  # keep a/an right
                art = "an" if new[0].lower() in "aeiou" else "a"
                w[i - 1] = art.capitalize() if w[i - 1][0].isupper() else art
            out.append({"text": " ".join(w), "old": base, "new": new})
    rng.shuffle(out)
    return out[:n]