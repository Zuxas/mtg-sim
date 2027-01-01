"""A match can be stopped at a turn boundary, copied, and both copies played on to the same
result (docs/PILOT-STEP2-DESIGN.md, 2a)."""
import contextlib
import io
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from data.deck import load_deck_from_file
from engine.match_engine import continue_match, run_match, start_match

A, B = "borosenergypostban", "esperblinkpostban"


def _key(r):
    return (r.winner, r.kill_turn, r.turn_count, r.final_life_a, r.final_life_b,
            r.damage_by_a, r.damage_by_b, r.win_method)


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        da = load_deck_from_file(APL_REGISTRY[A][2])[0]
        db = load_deck_from_file(APL_REGISTRY[B][2])[0]
        pa, pb = get_match_apl(A), get_match_apl(B)
    copied = 0
    for seed in range(7000, 7012):
        with contextlib.redirect_stdout(io.StringIO()):
            whole = _key(run_match(pa, da, pb, db, seed=seed, on_play=True))

            # The same game, stopped at the start of turn 3 and copied.
            random.seed(seed)                      # what run_match does for a seeded game
            run = start_match(pa, da, pb, db, True, 40, seed)
            result = continue_match(run, until_turn=3)
            if result is not None:
                assert _key(result) == whole, (seed, "ended before turn 3")
                continue
            twin = run.copy()
            first = _key(continue_match(run))
            second = _key(continue_match(twin))
        assert first == whole, (seed, "stopping and continuing changed the game", first, whole)
        assert second == whole, (seed, "the copy played a different game", second, whole)
        copied += 1
    assert copied >= 8, copied
    print("ok", copied, "games copied at turn 3 and continued to the same result")


if __name__ == "__main__":
    main()
