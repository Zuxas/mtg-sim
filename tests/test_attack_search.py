"""A pilot that searches its attacks (engine/search.py, docs/PILOT-STEP2-DESIGN.md 2c):
it is still its own deck's pilot, it plays whole games, a copy of the game never carries
older copies, and a forced attack is obeyed inside a playout."""
import contextlib
import io
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from data.deck import load_deck_from_file
from engine.match_engine import run_match
from engine.search import _AttackSearch, with_attack_search

A, B = "borosenergypostban", "esperblinkpostban"


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        da = load_deck_from_file(APL_REGISTRY[A][2])[0]
        db = load_deck_from_file(APL_REGISTRY[B][2])[0]
        plain, opp = get_match_apl(A), get_match_apl(B)
        smart = with_attack_search(get_match_apl(A), playouts=2, candidates=4)

    assert isinstance(smart, type(plain)) and isinstance(smart, _AttackSearch)
    assert not isinstance(plain, _AttackSearch), "the plain pilot's class is untouched"
    assert type(smart)._play_land_if_able is type(plain)._play_land_if_able

    searched = []
    real = type(smart)._search

    def spy(self, gs, snap, own, eligible):
        pick = real(self, gs, snap, own, eligible)
        searched.append((len(own), None if pick is None else len(pick)))
        return pick

    type(smart)._search = spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for seed in (1, 2):
                r = run_match(smart, da, opp, db, seed=seed, on_play=True)
                assert r.winner in ('a', 'b')
    finally:
        type(smart)._search = real
    assert searched, "it searched at least one attack"

    # A copy of the pilot drops the stored copy of the game.
    smart._turn_start = ("a game", 'a')
    twin = pickle.loads(pickle.dumps(smart))
    assert twin._turn_start is None and twin.search_playouts == 2

    # Inside a playout the forced attack is what gets declared, on that turn only.
    class _Card:
        def __init__(self, name):
            self.name = name
    smart._eligible = lambda gs: [_Card("Guide of Souls"), _Card("Guide of Souls"), _Card("Ocelot Pride")]
    type(plain).declare_attackers, kept = (lambda self, gs, opp: []), type(plain).declare_attackers
    try:
        class _GS:
            turn = 3
        smart._forced_attack = (3, {"Guide of Souls": 1, "Ocelot Pride": 1})
        assert sorted(c.name for c in smart.declare_attackers(_GS(), None)) == ["Guide of Souls", "Ocelot Pride"]
        _GS.turn = 4
        assert smart.declare_attackers(_GS(), None) == []
    finally:
        type(plain).declare_attackers = kept
    print("ok", len(searched), "attacks searched")


if __name__ == "__main__":
    main()
