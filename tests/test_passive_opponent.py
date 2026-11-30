"""#136: no deck may lose to an opponent that does nothing.

Every match APL with a deck file plays N games against a passive opponent
(keeps seven, casts nothing, never attacks or blocks). Any game it does not
win is a bug in the match APL or the match loop, not a matchup. Decks that
already dropped games when this check was added are listed in
tests/passive_opponent_baseline.json with their win count; a new deck in
that state, or a listed deck getting worse, fails. Fix one, then delete it.

Run: python tests/test_passive_opponent.py            (check)
     python tests/test_passive_opponent.py --update   (rewrite the baseline)
"""
import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BASELINE = os.path.join(ROOT, "tests", "passive_opponent_baseline.json")
N, SEED = 40, 3


def _passive():
    from apl.match_apl import MatchAPL

    class Passive(MatchAPL):
        def keep(self, hand, mulligans, on_play): return True
        def bottom(self, hand, n): return hand[:n]
        def main_phase(self, gs): pass
        def main_phase_match(self, gs, opponent): pass
        # the default main_phase2 casts everything castable
        def main_phase2(self, gs): pass
        def declare_attackers(self, gs, opponent): return []
        def declare_blockers(self, gs, opponent, attackers): return {}
    return Passive()


def wins_by_deck():
    """{registry key: wins out of N}, one key per (APL class, deck file)."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class
    from data.deck import load_deck_from_file
    from engine.match_runner import run_match_set
    out, seen = {}, set()
    for key, (module, cls) in sorted(MATCH_APL_REGISTRY.items()):
        deck = (APL_REGISTRY.get(key) or (None, None, None))[2]
        if not (isinstance(deck, str) and deck.endswith(".txt")) or (cls, deck) in seen:
            continue
        seen.add((cls, deck))
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                main, _sb = load_deck_from_file(os.path.join(ROOT, deck))
                r = run_match_set(_load_class(module, cls)(), main, _passive(), main,
                                  n=N, seed=SEED)
                out[key] = r.a_wins
            except Exception as e:   # a crash is a loss to nothing too
                out[key] = f"error: {type(e).__name__}: {e}"[:120]
    return out


def losers(results):
    return {k: v for k, v in results.items() if v != N}


def regressions(results):
    known = json.load(open(BASELINE, encoding="utf-8"))
    bad = {}
    for k, v in losers(results).items():
        was = known.get(k)
        if was is None or isinstance(v, str) != isinstance(was, str) or (
                not isinstance(v, str) and v < was):
            bad[k] = {"now": v, "baseline": was}
    return bad


def test_no_new_losses_to_a_passive_opponent():
    bad = regressions(wins_by_deck())
    assert not bad, f"of {N} games against an opponent that does nothing: {bad}"


if __name__ == "__main__":
    res = wins_by_deck()
    if "--update" in sys.argv:
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(losers(res), f, indent=1, sort_keys=True)
            f.write("\n")
    else:
        bad = regressions(res)
        assert not bad, f"of {N} games against an opponent that does nothing: {bad}"
    print(f"decks: {len(res)}  dropping games to a passive opponent: {len(losers(res))}")
