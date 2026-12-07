"""#139: a match APL must make decisions about its own deck.

For every registry key with a deck file, the deck's core cards
(mainboard, nonland, 3+ copies) are looked up by name in the APL's source,
following the classes it inherits from inside apl/. The APL checked is the
one a match uses: the match APL, or the goldfish APL when there is none.
An entry "drifts" when
half or more of the core cards are never named: that is another deck's brain.

Entries that already drifted when this check was added are listed in
tests/apl_deck_drift_baseline.json, so the check fails on NEW drift only;
fix an APL, then delete its entry.

Run: python tests/test_apl_deck_drift.py            (check)
     python tests/test_apl_deck_drift.py --update   (rewrite the baseline)
     python tests/test_apl_deck_drift.py --report   (print every drifted entry)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BASELINE = os.path.join(ROOT, "tests", "apl_deck_drift_baseline.json")
THRESHOLD = 0.5
_LINE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")
_IMPORT = re.compile(r"^\s*from\s+(apl\.\w+)\s+import", re.M)
# framework files every APL inherits from; they name no deck's cards on purpose
_FRAMEWORK = {"apl.match_apl", "apl.aware_match_apl", "apl.base_apl", "apl.mulligan"}


def _lands():
    dump = os.path.join(ROOT, "data", "rules_reference", "scryfall_oracle_cards.json")
    out = set()
    for card in json.load(open(dump, encoding="utf-8")):
        if "Land" in card.get("type_line", "").split(" // ")[0]:
            out.add(card["name"])
            out.add(card["name"].split(" // ")[0])
    return out


def core_cards(deck_path, lands):
    core = []
    for line in open(deck_path, encoding="utf-8", errors="replace"):
        s = line.strip()
        if s.lower().startswith("sideboard"):
            break
        if s.startswith(("//", "#")):
            continue
        hit = _LINE.match(line)
        if hit and int(hit.group(1)) >= 3 and hit.group(2) not in lands:
            core.append(hit.group(2))
    return core


def apl_source(module, seen=None):
    """Source of an apl module plus the apl modules it imports from."""
    seen = set() if seen is None else seen
    if module in seen or module in _FRAMEWORK:
        return ""
    seen.add(module)
    path = os.path.join(ROOT, *module.split(".")) + ".py"
    if not os.path.exists(path):
        return ""
    src = open(path, encoding="utf-8", errors="replace").read()
    return src + "".join(apl_source(m, seen) for m in _IMPORT.findall(src))


def drifted():
    """{registry key: {"apl", "deck", "missing"}} for entries at/over THRESHOLD."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY
    lands = _lands()
    out = {}
    for key, (gold_module, _cls, deck) in sorted(APL_REGISTRY.items()):
        # the pilot a match actually uses: the match APL, else (get_match_apl's
        # fallback) the goldfish APL. Walking only MATCH_APL_REGISTRY let a
        # de-registered borrowed key drop out of the check as if fixed.
        module = MATCH_APL_REGISTRY.get(key, (gold_module,))[0]
        if not (isinstance(deck, str) and deck.endswith(".txt")):
            continue
        path = os.path.join(ROOT, deck)
        if not os.path.exists(path):
            continue
        core = core_cards(path, lands)
        src = apl_source(module)
        missing = sorted(c for c in core if c.split(" // ")[0] not in src)
        if core and len(missing) / len(core) >= THRESHOLD:
            out[key] = {"apl": module, "deck": deck, "missing": missing}
    return out


def test_no_new_drift():
    known = json.load(open(BASELINE, encoding="utf-8"))
    new = {k: v for k, v in drifted().items() if k not in known}
    assert not new, (
        "match APL never names half or more of its deck's core cards "
        "(register a dedicated APL, or GenericMatchAPL plus a "
        f"mismodeled_matchups.py flag): {new}")


def test_baseline_has_no_fixed_entries():
    now = drifted()
    stale = sorted(k for k in json.load(open(BASELINE, encoding="utf-8")) if k not in now)
    assert not stale, f"fixed already -- remove from the baseline: {stale}"


if __name__ == "__main__":
    if "--update" in sys.argv:
        d = drifted()
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"baseline: {len(d)} registry keys")
    elif "--report" in sys.argv:
        for k, v in drifted().items():
            print(f"{k}: {v['apl']} never names {len(v['missing'])}: {', '.join(v['missing'])}")
    else:
        test_no_new_drift()
        test_baseline_has_no_fixed_entries()
        print("ok")
