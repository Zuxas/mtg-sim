"""A shock land is not paid for at low life.

Playing a shock land always cost 2 life, so a pilot at 3 life went to 1 for a land. At
GameState.SHOCK_LIFE_FLOOR life or less the land enters tapped and no life is paid.

Run: python tests/test_shock_land_low_life.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from data.deck import load_deck_from_file      # noqa: E402
from engine.game_state import GameState        # noqa: E402

SHOCK = "Godless Shrine"


def _shock():
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file("decks/esper_blink_modern.txt")
    return next(c for c in main if c.name == SHOCK)


def _play_at(life):
    gs = GameState(mainboard=[], on_play=True)
    land = _shock()
    gs.life = life
    gs.zones.hand.append(land)
    with contextlib.redirect_stdout(io.StringIO()):
        assert gs.play_land(land)
    return gs, land


def test_low_life_takes_it_tapped():
    gs, land = _play_at(GameState.SHOCK_LIFE_FLOOR - 1)
    assert gs.life == GameState.SHOCK_LIFE_FLOOR - 1, "no life paid"
    assert land in gs.zones.battlefield and land.tapped
    assert gs.mana_pool.total() == 0, "a tapped land makes no mana this turn"


def test_healthy_life_still_pays():
    gs, land = _play_at(20)
    assert gs.life == 18
    assert gs.mana_pool.total() == 1


if __name__ == "__main__":
    test_low_life_takes_it_tapped()
    test_healthy_life_still_pays()
    print("ok")
