"""#131: every key in a card-handler table must be a name the deck loader can
give a card: a Scryfall oracle name ("A // B" for split cards and rooms) or one
face of it. Anything else never fires. Arena-only names go in ARENA_NAMES in
data/deck.py (the loader maps them to the paper name), not in a handler table.

Needs data/rules_reference/scryfall_oracle_cards.json
(scripts/fetch_scryfall_bulk.sh); skips without it.

Run: python tests/test_handler_keys_are_cards.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DUMP = os.path.join(ROOT, "data", "rules_reference", "scryfall_oracle_cards.json")
TABLES = ("ETB_EFFECTS", "SPELL_EFFECTS", "LANDFALL_GROW", "LANDFALL_MILL",
          "LANDFALL_DOUBLE", "LANDFALL_QUEST")


def _card_names():
    names = set()
    for c in json.load(open(DUMP, encoding="utf-8")):
        names.add(c["name"])
        names.update(c["name"].split(" // "))
        names.update(f.get("name", "") for f in c.get("card_faces") or [])
    return names


def unknown_keys():
    """{table: sorted keys that are not card names}."""
    from engine import card_effects
    import engine.card_handlers_verified  # noqa: F401  (registers its handlers)
    names = _card_names()
    out = {}
    for table in TABLES:
        bad = sorted(k for k in getattr(card_effects, table) if k not in names)
        if bad:
            out[table] = bad
    return out


def test_every_handler_key_is_a_card():
    bad = unknown_keys()
    assert not bad, f"handler registered under a name that is not a card: {bad}"


if __name__ == "__main__":
    if not os.path.exists(DUMP):
        print("SKIP: no Scryfall dump (run scripts/fetch_scryfall_bulk.sh)")
        sys.exit(0)
    test_every_handler_key_is_a_card()
    print("PASS test_every_handler_key_is_a_card")
