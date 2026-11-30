"""A fetch land costs 1 life; Fabled Passage does not.

Run: python tests/test_fetch_life.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.game_state import GameState


def _land(name, type_line):
    c = Card(name=name, mana_cost="", cmc=0, type_line=type_line)
    c.tags = {Tag.LAND}
    return c


def _life_after_fetching(fetch_name):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
        gs.zones.library = [_land("Forest", "Basic Land - Forest") for _ in range(5)]
        fetch = _land(fetch_name, "Land")
        gs.zones.hand = [fetch]
        gs.land_played = False
        assert gs.play_land(fetch)
    assert fetch in gs.zones.graveyard, f"{fetch_name} was not sacrificed"
    return gs.life


def test_fabled_passage_costs_no_life():
    assert _life_after_fetching("Fabled Passage") == 20


def test_a_true_fetch_still_costs_one():
    assert _life_after_fetching("Windswept Heath") == 19
    assert _life_after_fetching("Prismatic Vista") == 19


if __name__ == "__main__":
    test_fabled_passage_costs_no_life()
    test_a_true_fetch_still_costs_one()
    print("test_fetch_life: OK")
