"""#131: every key in a card-handler table must be a real card name.

A handler under a name no card has can never fire (or fires for a card that
does not have that effect). Names are checked against the Scryfall dump;
"A / B" is accepted for the split card "A // B". Keys that already failed
when this check was added are in tests/handler_keys_baseline.json (mostly
Arena-only names the dump does not carry); the list can only shrink.

Run: python tests/test_handler_keys_are_cards.py            (check)
     python tests/test_handler_keys_are_cards.py --update   (rewrite the baseline)
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BASELINE = os.path.join(ROOT, "tests", "handler_keys_baseline.json")
TABLES = ("ETB_EFFECTS", "SPELL_EFFECTS", "LANDFALL_GROW", "LANDFALL_MILL",
          "LANDFALL_DOUBLE", "LANDFALL_QUEST")


def _card_names():
    dump = os.path.join(ROOT, "data", "rules_reference", "scryfall_oracle_cards.json")
    names = set()
    for c in json.load(open(dump, encoding="utf-8")):
        names.add(c["name"])
        names.update(c["name"].split(" // "))
        names.update(f.get("name", "") for f in c.get("card_faces") or [])
        names.update(n for n in (c.get("flavor_name"), c.get("printed_name")) if n)
    return names


def unknown_keys():
    """{table: sorted keys that are not card names}."""
    from engine import card_effects
    import engine.card_handlers_verified  # noqa: F401  (registers its handlers)
    names = _card_names()
    out = {}
    for table in TABLES:
        bad = sorted(k for k in getattr(card_effects, table)
                     if k not in names and k.replace(" / ", " // ") not in names)
        if bad:
            out[table] = bad
    return out


def test_no_new_unknown_keys():
    known = json.load(open(BASELINE, encoding="utf-8"))
    new = {t: [k for k in keys if k not in known.get(t, [])] for t, keys in unknown_keys().items()}
    new = {t: k for t, k in new.items() if k}
    assert not new, f"handler registered under a name that is not a card: {new}"


def test_baseline_has_no_fixed_entries():
    now = unknown_keys()
    stale = {t: [k for k in keys if k not in now.get(t, [])]
             for t, keys in json.load(open(BASELINE, encoding="utf-8")).items()}
    stale = {t: k for t, k in stale.items() if k}
    assert not stale, f"fixed already -- remove from the baseline: {stale}"


if __name__ == "__main__":
    if "--update" in sys.argv:
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(unknown_keys(), f, indent=1, sort_keys=True)
            f.write("\n")
    else:
        test_no_new_unknown_keys()
        test_baseline_has_no_fixed_entries()
    print("unknown handler keys:", sum(len(v) for v in unknown_keys().values()))
