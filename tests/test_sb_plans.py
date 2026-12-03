"""#128: a pilot's sideboard plan must be playable with its own 75.

For every match pilot and its registered deck file, each SB_PLANS and
MATCHUP_SB_PLANS entry is applied the way engine.bo3_match does it. A plan is
broken when the engine could not make every card move it asks for: a card
that is not in the sideboard (IN) or the main deck (OUT), too few copies, an
entry it cannot read, or more cards one way than the other.

Plans that were already broken when this check was added are listed in
tests/sb_plans_baseline.json with the number of moves that fail, so the check
fails on NEW breakage; fix a plan, then delete its entry (or run --update).

Run: python tests/test_sb_plans.py            (check)
     python tests/test_sb_plans.py --update   (rewrite the baseline)
     python tests/test_sb_plans.py --report   (per-deck summary)
"""
import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
BASELINE = os.path.join(ROOT, "tests", "sb_plans_baseline.json")


def broken_plans():
    """{registry key: {"SB_PLANS/aggro": moves that cannot be made, ...}}.

    One entry per (pilot class, deck file): aliases of the same pair are
    reported under the first key in sorted order."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class
    from data.deck import load_deck_from_file
    from engine import sideboard
    from engine.sideboard import apply_sideboard_plan_counted, plan_lines

    out, seen = {}, set()
    sink = io.StringIO()
    for key in sorted(MATCH_APL_REGISTRY):
        deck_path = next((x for x in APL_REGISTRY.get(key, ()) if str(x).endswith(".txt")), None)
        if not deck_path or not os.path.exists(deck_path):
            continue
        mod, cls_name = MATCH_APL_REGISTRY[key][:2]
        if (mod, cls_name, deck_path) in seen:
            continue
        seen.add((mod, cls_name, deck_path))
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            try:
                cls = _load_class(mod, cls_name)
                main, side = load_deck_from_file(deck_path)[:2]
            except Exception:
                continue
        bad = {}
        for attr in ("SB_PLANS", "MATCHUP_SB_PLANS"):
            for opp, plan in sorted((getattr(cls, attr, None) or {}).items()):
                if not plan:
                    continue
                sb_in, sb_out = plan_lines(plan[0]), plan_lines(plan[1])
                sideboard._WARNED.clear()
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    _, skipped = apply_sideboard_plan_counted(main, side, sb_in, sb_out)
                if skipped:
                    bad[f"{attr}/{opp}"] = skipped
        if bad:
            out[key] = bad
    return out


def _load():
    return json.load(open(BASELINE, encoding="utf-8"))


def test_no_new_broken_plans():
    known = _load()
    worse = {k: {p: n for p, n in plans.items() if n > known.get(k, {}).get(p, 0)}
             for k, plans in broken_plans().items()}
    worse = {k: v for k, v in worse.items() if v}
    assert not worse, f"sideboard plans the deck cannot play (moves that fail): {worse}"


def test_baseline_has_no_fixed_entries():
    now = broken_plans()
    stale = {k: {p: n for p, n in plans.items() if now.get(k, {}).get(p, 0) < n}
             for k, plans in _load().items()}
    stale = {k: v for k, v in stale.items() if v}
    assert not stale, f"fixed or improved -- update the baseline (--update): {stale}"


def report():
    now = broken_plans()
    rows = sorted(((sum(p.values()), len(p), k) for k, p in now.items()), reverse=True)
    print(f"{len(rows)} decks, {sum(r[1] for r in rows)} broken plans, "
          f"{sum(r[0] for r in rows)} card moves that fail")
    for moves, plans, key in rows:
        print(f"  {key:38s} {plans:2d} plans  {moves:3d} moves")


if __name__ == "__main__":
    if "--update" in sys.argv:
        now = broken_plans()
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(now, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"baseline: {sum(len(p) for p in now.values())} broken plans in {len(now)} decks")
    elif "--report" in sys.argv:
        report()
    else:
        test_no_new_broken_plans()
        test_baseline_has_no_fixed_entries()
        print("test_sb_plans: OK")
