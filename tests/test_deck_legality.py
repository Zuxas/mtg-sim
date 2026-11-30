"""#138: a deck file must not contain a card that is banned in its format.

Legality comes from the Scryfall dump (`legalities[format] == "banned"`) plus
the hand-kept override in gen/ban_list.py. Deck files that already broke the
rule when this check was added are listed in tests/deck_legality_baseline.json
so the check can fail on NEW violations; fix a deck, then delete its entry.

Run: python tests/test_deck_legality.py            (check)
     python tests/test_deck_legality.py --update   (rewrite the baseline)
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BASELINE = os.path.join(ROOT, "tests", "deck_legality_baseline.json")
FORMATS = ("standard", "pioneer", "modern", "legacy")
_LINE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")


def _banned_sets():
    from gen.ban_list import BANNED_BY_FORMAT
    banned = {f: set(BANNED_BY_FORMAT.get(f, ())) for f in FORMATS}
    dump = os.path.join(ROOT, "data", "rules_reference", "scryfall_oracle_cards.json")
    for card in json.load(open(dump, encoding="utf-8")):
        for f in FORMATS:
            if card.get("legalities", {}).get(f) == "banned":
                banned[f].add(card["name"])
                banned[f].add(card["name"].split(" // ")[0])
    return banned


def violations():
    """{deck file: sorted banned card names}."""
    banned = _banned_sets()
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "decks", "*.txt"))):
        m = re.search(r"_(%s)\.txt$" % "|".join(FORMATS), path)
        if not m:
            continue
        names = set()
        for line in open(path, encoding="utf-8", errors="replace"):
            if line.lstrip().startswith(("//", "#")):
                continue
            hit = _LINE.match(line)
            if hit and hit.group(2) in banned[m.group(1)]:
                names.add(hit.group(2))
        if names:
            out["decks/" + os.path.basename(path)] = sorted(names)
    return out


def test_no_new_banned_cards():
    known = json.load(open(BASELINE, encoding="utf-8"))
    new = {p: [c for c in cards if c not in known.get(p, [])]
           for p, cards in violations().items()}
    new = {p: c for p, c in new.items() if c}
    assert not new, f"banned cards in deck files: {new}"


def test_baseline_has_no_fixed_entries():
    now = violations()
    stale = {p: [c for c in cards if c not in now.get(p, [])]
             for p, cards in json.load(open(BASELINE, encoding="utf-8")).items()}
    stale = {p: c for p, c in stale.items() if c}
    assert not stale, f"fixed already -- remove from the baseline: {stale}"


if __name__ == "__main__":
    if "--update" in sys.argv:
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(violations(), f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"baseline: {len(violations())} deck files")
    else:
        test_no_new_banned_cards()
        test_baseline_has_no_fixed_entries()
        print("test_deck_legality: OK")
