"""Minimal pairs for the ear warm-up: two words that differ only in a sound Thai speakers tend to merge."""
import random

from stats import GROUPS

PAIRS = {
    "L / R": "light right, lock rock, long wrong, fly fry, glass grass, collect correct, play pray, lead read",
    "TH": "think sink, three tree, thank tank, mouth mouse, thin tin, then den, they day, breathe breeze",
    "V / W": "vest west, vine wine, vet wet, veil whale, verse worse, vent went",
    "S / Z / SH / CH": "sip ship, sea she, sour shower, chip ship, cheap sheep, watch wash, rice rise, bus buzz",
    "Long vs short vowels": "sheep ship, seat sit, leave live, feel fill, pool pull, fool full, heat hit",
    "Open vowels (a / e / u)": "bad bed, cat cut, hat hot, man men, cap cup, sad said",
    "Final consonants": "bag back, ride right, buy bike, tie time, see seed, pay paid, cab cap",
    "Consonant clusters": "play pay, grow go, tree tea, free fee, stay say, spin pin",
}
PAIRS = {g: [tuple(p.split()) for p in s.split(", ")] for g, s in PAIRS.items()}
assert set(PAIRS) == set(GROUPS)


def group_for(focus):
    """A sound group for a focus that may be a group name, a single phone, or empty."""
    if focus in PAIRS:
        return focus
    return next((g for g, ph in GROUPS.items() if ph and focus in ph), None)


def pick(group, rng=random):
    a, b = rng.choice(PAIRS[group])
    return {"group": group, "pair": f"{a} / {b}", "options": [a, b], "played": rng.choice([a, b])}
