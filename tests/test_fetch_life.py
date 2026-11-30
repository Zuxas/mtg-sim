"""Fetch lands: life cost, and whether the land they find enters tapped.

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


def _fetch(fetch_name, lands_already=0):
    """Play the fetch with `lands_already` Forests on the battlefield.
    Returns (game state, mana added by the play)."""
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
        gs.zones.library = [_land("Forest", "Basic Land - Forest") for _ in range(5)]
        gs.zones.battlefield = [_land("Forest", "Basic Land - Forest") for _ in range(lands_already)]
        fetch = _land(fetch_name, "Land")
        gs.zones.hand = [fetch]
        gs.land_played = False
        before = gs.mana_pool.total()
        assert gs.play_land(fetch)
    assert fetch in gs.zones.graveyard, f"{fetch_name} was not sacrificed"
    assert sum(1 for c in gs.zones.battlefield if c.is_land()) == lands_already + 1
    return gs, gs.mana_pool.total() - before


def _life_after_fetching(fetch_name):
    return _fetch(fetch_name)[0].life


def test_escape_tunnel_is_a_fetch_for_a_tapped_basic():
    # "{T}, Sacrifice this land: Search your library for a basic land card,
    # put it onto the battlefield tapped". It has no mana ability.
    for name in ("Escape Tunnel", "Evolving Wilds", "Terramorphic Expanse"):
        gs, mana = _fetch(name, lands_already=5)
        assert gs.life == 20 and mana == 0, (name, gs.life, mana)


def test_escape_tunnel_gives_two_landfalls():
    from data.card import Tag as T
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
        gs.zones.library = [_land("Forest", "Basic Land - Forest") for _ in range(5)]
        chocobo = Card(name="Sazh's Chocobo", mana_cost="{G}", cmc=1,
                       type_line="Creature - Bird", power="0", toughness="1")
        chocobo.tags = {T.CREATURE}
        tunnel = _land("Escape Tunnel", "Land")
        gs.zones.battlefield, gs.zones.hand, gs.land_played = [chocobo], [tunnel], False
        gs.play_land(tunnel)
    assert chocobo.counters == 2, chocobo.counters


def test_fabled_passage_basic_is_tapped_until_four_lands():
    assert _fetch("Fabled Passage", lands_already=2)[1] == 0     # 3 lands after: tapped
    assert _fetch("Fabled Passage", lands_already=3)[1] == 1     # 4 lands after: untapped
    assert _fetch("Windswept Heath", lands_already=0)[1] == 1    # a true fetch: untapped


def test_fabled_passage_costs_no_life():
    assert _life_after_fetching("Fabled Passage") == 20


def test_a_true_fetch_still_costs_one():
    assert _life_after_fetching("Windswept Heath") == 19
    assert _life_after_fetching("Prismatic Vista") == 19


if __name__ == "__main__":
    test_fabled_passage_costs_no_life()
    test_a_true_fetch_still_costs_one()
    test_escape_tunnel_is_a_fetch_for_a_tapped_basic()
    test_escape_tunnel_gives_two_landfalls()
    test_fabled_passage_basic_is_tapped_until_four_lands()
    print("test_fetch_life: OK")
