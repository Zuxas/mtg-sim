"""Keyword tagging guard (#140): a creature must not carry a combat keyword that
Scryfall does not list for it, except the documented conditional self-grants the
tagger knowingly treats as always-on. Catches a new "tagged a keyword from any
text that mentions it" regression. Run: python tests/test_keyword_tags_vs_scryfall.py"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.card_db import CardDB
from engine.keywords import KWTag
from data.deck import load_deck_from_file

# KWTag abilities whose names are Scryfall keyword names (so a Scryfall lookup
# can confirm them). Role/ETB tags are not Scryfall keywords and are excluded.
_SCRYFALL_NAMED = {
    KWTag.FLYING, KWTag.REACH, KWTag.MENACE, KWTag.TRAMPLE, KWTag.SHADOW,
    KWTag.FEAR, KWTag.INTIMIDATE, KWTag.FIRST_STRIKE, KWTag.DOUBLE_STRIKE,
    KWTag.DEATHTOUCH, KWTag.LIFELINK, KWTag.VIGILANCE, KWTag.HASTE,
    KWTag.DEFENDER, KWTag.INDESTRUCTIBLE, KWTag.HEXPROOF, KWTag.WARD,
    KWTag.PROTECTION, KWTag.SHROUD, KWTag.FLASH, KWTag.PROWESS,
    KWTag.UNDYING, KWTag.PERSIST, KWTag.DREDGE,
}


def _norm(tag):
    # KWTag.FIRST_STRIKE == "first_strike"; Scryfall says "First strike".
    return str(tag).replace("_", " ").lower()


# Cards the tagger knowingly tags always-on though the keyword is CONDITIONAL
# (TAG_CONDITIONAL_SELF_GRANTS). Each is the pilot-visible approximation; the
# value is why. A card leaves this list only once the engine checks its
# condition (CONDITION_CHECKED_BY_ENGINE) or the tag is dropped. See #140.
ALLOWED_CONDITIONAL = {
    "Keen-Eyed Curator":   "trample",      # only with four or more card types exiled with it
    "Stoic Sphinx":        "hexproof",     # only while it is not your turn (right on the opponent's turn)
    "Kaito, Bane of Nightmares": "hexproof",  # only on your turn
    "Burnout Bashtronaut": "double strike",   # only at max speed
    "Razorkin Needlehead": "first strike",    # oracle wording trips the tagger; not an actual ability
}


def _distinct_cards():
    seen = {}
    for f in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "decks", "*.txt")):
        try:
            main, sb = load_deck_from_file(f)
        except Exception:
            continue
        for c in list(main) + list(sb):
            seen.setdefault(c.name, c)
    return seen


def _mistags():
    db = CardDB()
    out = {}
    for name, c in _distinct_cards().items():
        tagged = {_norm(t) for t in getattr(c, "tags", set()) if t in _SCRYFALL_NAMED}
        scry = {k.lower() for k in db.keywords(name)}
        extra = tagged - scry
        if extra:
            out[name] = extra
    return out


def test_no_creature_is_tagged_a_keyword_scryfall_denies_outside_the_allowlist():
    mistags = _mistags()
    unexpected = {n: sorted(v) for n, v in mistags.items() if n not in ALLOWED_CONDITIONAL}
    assert not unexpected, (
        "creatures tagged a combat keyword Scryfall does not list, not in the "
        f"conditional allowlist (#140): {unexpected}")


def test_allowlist_has_no_stale_entries():
    mistags = _mistags()
    stale = [n for n in ALLOWED_CONDITIONAL if n not in mistags]
    assert not stale, (
        f"these no longer mistag, remove them from ALLOWED_CONDITIONAL: {stale}")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
