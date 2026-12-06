"""Primeval Titan and Scapeshift put REAL lands onto the battlefield tapped,
not `mana_pool.flex += N` (#231/#239). Run: python tests/test_titan_scapeshift_fetch.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
import engine.card_handlers_verified as H


def _forest():
    return Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest",
                oracle_text="", colors=[], tags={Tag.LAND})


def _gs(lib_lands=0):
    gs = GameState(mainboard=[], on_play=True)
    gs.turn = 5
    gs.zones.library.extend(_forest() for _ in range(lib_lands))
    return gs


def test_titan_puts_two_lands_in_tapped_and_makes_no_mana_without_amulet():
    gs = _gs(lib_lands=6)
    before_lib, before_bf = len(gs.zones.library), len(gs.zones.battlefield)
    H._primeval_titan_etb(gs, Card(name="Primeval Titan", mana_cost="{4}{G}{G}", cmc=6,
                                   type_line="Creature - Giant", colors=["G"]))
    assert len(gs.zones.library) == before_lib - 2          # two real lands left the library
    assert len(gs.zones.battlefield) == before_bf + 2
    fetched = [c for c in gs.zones.battlefield if c.is_land()]
    assert len(fetched) == 2 and all(c.tapped for c in fetched)
    assert gs.mana_pool.total() == 0                        # tapped lands: no phantom mana


def test_titan_fetches_up_to_available_lands():
    gs = _gs(lib_lands=1)
    H._primeval_titan_etb(gs, Card(name="Primeval Titan", mana_cost="{4}{G}{G}", cmc=6,
                                   type_line="Creature - Giant", colors=["G"]))
    assert sum(c.is_land() for c in gs.zones.battlefield) == 1   # only one was there to find


def test_titan_with_amulet_untaps_the_lands_for_mana():
    gs = _gs(lib_lands=6)
    gs._amulet_of_vigor_active = True
    H._primeval_titan_etb(gs, Card(name="Primeval Titan", mana_cost="{4}{G}{G}", cmc=6,
                                   type_line="Creature - Giant", colors=["G"]))
    fetched = [c for c in gs.zones.battlefield if c.is_land()]
    assert len(fetched) == 2 and not any(c.tapped for c in fetched)
    assert gs.mana_pool.total() == 2                        # Amulet untapped both -> 2 mana


def test_scapeshift_no_amulet_keeps_lands_and_adds_no_mana():
    gs = _gs(lib_lands=6)
    gs.zones.battlefield.extend(_forest() for _ in range(3))  # 3 lands already in play
    for c in gs.zones.battlefield:
        c.tapped = False
    lib_before = len(gs.zones.library)
    H._scapeshift_spell(gs, Card(name="Scapeshift", mana_cost="{2}{G}{G}", cmc=4,
                                 type_line="Sorcery", colors=["G"]))
    assert sum(c.is_land() for c in gs.zones.battlefield) == 3   # unchanged
    assert len(gs.zones.library) == lib_before                  # nothing fetched
    assert gs.mana_pool.total() == 0                            # no phantom ramp


def test_scapeshift_with_amulet_sacrifices_and_refetches_untapped():
    gs = _gs(lib_lands=6)
    gs.zones.battlefield.extend(_forest() for _ in range(3))
    gs._amulet_of_vigor_active = True
    H._scapeshift_spell(gs, Card(name="Scapeshift", mana_cost="{2}{G}{G}", cmc=4,
                                 type_line="Sorcery", colors=["G"]))
    lands = [c for c in gs.zones.battlefield if c.is_land()]
    assert len(lands) == 3 and not any(c.tapped for c in lands)  # 3 sacrificed, 3 fetched untapped
    assert gs.mana_pool.total() == 3
    assert sum(c.is_land() for c in gs.zones.graveyard) == 3     # the sacrificed ones


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
