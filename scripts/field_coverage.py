#!/usr/bin/env python3
"""How much of a format's field can the sim actually play? (#138)

    python scripts/field_coverage.py [--format standard_current] [--top 30]

For every archetype in format_config's field, one of:
  dedicated  its own match pilot
  shared     runs on a pilot written for another deck (or flagged BORROWED APL)
  goldfish   a goldfish APL only, no match pilot
  missing    no APL, or the only deck file is for another format
plus "banned" when its deck file is in tests/deck_legality_baseline.json.
Report only: exits 0. Anything at or above --warn percent that is missing is
printed as a GitHub Actions warning.
"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _stem(text):
    for cut in ("apl.", "decks/", ".txt", "_match", "_standard", "_modern", "_pioneer", "_legacy"):
        text = text.replace(cut, "")
    return text


def classify(name, fmt_cfg, base, apl_reg, match_reg, borrowed, illegal):
    """(status, registry key or None, deck file or None, has banned cards)."""
    plain = name.lower().replace(" ", "").replace("-", "")
    key = fmt_cfg.get("keys", {}).get(name, plain)
    entry = apl_reg.get(key)
    deck = entry[2] if isinstance(entry, tuple) and len(entry) >= 3 else None
    if not entry or not deck or not str(deck).endswith(f"_{base}.txt"):
        return "missing", None, None, False
    banned = deck in illegal
    if key not in match_reg:
        return "goldfish", key, deck, banned
    # ponytail: "shared" is judged by file names (pilot module vs deck file),
    # plus the measured BORROWED list. Swap for apl_deck_drift_baseline.json
    # if a renamed module ever misleads it.
    module = match_reg[key][0]
    if key in borrowed or _stem(module) != _stem(deck):
        return "shared", key, deck, banned
    return "dedicated", key, deck, banned


def coverage(fmt, top=30):
    from format_config import get_format, get_field
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY
    from mismodeled_matchups import BORROWED_APL
    cfg = get_format(fmt)
    base = cfg.get("base", fmt)
    path = os.path.join(ROOT, "tests", "deck_legality_baseline.json")
    illegal = set(json.load(open(path, encoding="utf-8"))) if os.path.exists(path) else set()
    return [(name, share) + classify(name, cfg, base, APL_REGISTRY, MATCH_APL_REGISTRY,
                                     BORROWED_APL, illegal)
            for name, share in get_field(fmt, top).items()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="standard_current")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--warn", type=float, default=2.0)
    args = ap.parse_args()
    rows = coverage(args.format, args.top)
    totals = {}
    print(f"{'archetype':24} share  status     key / note")
    for name, share, status, key, deck, banned in rows:
        totals[status] = totals.get(status, 0) + share
        note = (key or "") + ("  [banned cards in list]" if banned else "")
        print(f"{name:24} {share:5.1f}  {status:10} {note}")
    listed = sum(r[1] for r in rows)
    print(f"\nlisted {listed:.1f}% of seats: " + ", ".join(
        f"{k} {v:.1f}" for k, v in sorted(totals.items(), key=lambda kv: -kv[1])))
    print(f"banned cards in the list: {sum(r[1] for r in rows if r[5]):.1f}")
    print("[!UNVALIDATED] a field-weighted number over this field covers only the "
          "dedicated and shared rows.")
    for name, share, status, *_ in rows:
        if status == "missing" and share >= args.warn:
            print(f"::warning::{args.format}: {name} is {share}% of seats and has no pilot")


if __name__ == "__main__":
    main()
