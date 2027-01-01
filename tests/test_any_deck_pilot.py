"""The any-deck pilot (engine/search.py): no deck knowledge, searches its main-phase choices
on copies of the game. It plays whole games, its choices are searched from inside the main
phase, and a forced choice in a copy is carried out once."""
import contextlib
import io
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from apl.match_apl import GenericMatchAPL
from data.deck import load_deck_from_file
from engine.match_engine import run_match
from engine.search import any_deck_pilot

A, B = "izzetprowesspostban", "borosenergypostban"


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        da = load_deck_from_file(APL_REGISTRY[A][2])[0]
        db = load_deck_from_file(APL_REGISTRY[B][2])[0]
    plain = any_deck_pilot(0)
    smart = any_deck_pilot(2, candidates=4)
    assert isinstance(smart, GenericMatchAPL) and type(smart) is type(plain)
    assert pickle.loads(pickle.dumps(smart)).search_playouts == 2

    stages, picks = [], []
    real = type(smart)._best

    def spy(self, stage, candidates, arm):
        pick = real(self, stage, candidates, arm)
        stages.append(stage)
        if stage == 'main':
            picks.append(pick[0])
        return pick

    type(smart)._best = spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for seed in (1, 2):
                for pilot in (plain, smart):
                    r = run_match(pilot, da, get_match_apl(B), db, seed=seed, on_play=True)
                    assert r.winner in ('a', 'b')
    finally:
        type(smart)._best = real
    assert 'main' in stages, stages
    assert set(picks) <= {"land", "cast", "plain", "stop"} and picks, picks

    # A forced choice is consumed: "stop" casts nothing and is gone afterwards.
    class _GS:
        def __getattr__(self, name):
            raise AssertionError("a forced stop must not touch the game (%s)" % name)
    smart._forced_main = ("stop",)
    smart.main_phase_match(_GS(), None)
    assert smart._forced_main is None
    print("ok", len(picks), "main-phase choices searched:", sorted(set(picks)))


if __name__ == "__main__":
    main()
