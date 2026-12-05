"""Amulet Titan: Spelunking and Arboreal Grazer resolve once, in a match and
goldfishing.

The pilot (apl/amulet_titan.py, which the match pilot runs) puts the land in
and draws the card itself. The engine also has a handler for both cards; when
both ran, each card ramped twice and Spelunking drew two. The pilot now lists
the cards it resolves (RESOLVED_HERE) and the engine skips their handlers.

Run: python tests/test_amulet_match_single_etb.py
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.deck import load_deck_from_file
from engine.game_state import GameState
from apl.amulet_titan_match import AmuletTitanMatchAPL

DECK, _ = load_deck_from_file("decks/amulet_titan_modern.txt")


def _card(name):
    return copy.copy(next(c for c in DECK if c.name == name))


def _turn(spell):
    """Three Forests out, the spell and three more Forests in hand. Returns
    (lands that entered this turn, cards drawn)."""
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp, opp._match_opp = opp, gs
    gs.turn = 3
    gs.zones.battlefield = [_card("Forest") for _ in range(3)]
    gs.zones.hand = [_card(spell)] + [_card("Forest") for _ in range(3)]
    gs.zones.library = [_card("Forest") for _ in range(10)]
    AmuletTitanMatchAPL().main_phase_match(gs, opp)
    lands = sum(1 for c in gs.zones.battlefield if c.is_land()) - 3
    return lands, 10 - len(gs.zones.library)


def test_spelunking_draws_one_and_ramps_one():
    lands, drawn = _turn("Spelunking")
    assert (lands, drawn) == (2, 1), (lands, drawn)   # the land drop + Spelunking's land


def test_arboreal_grazer_ramps_one():
    lands, drawn = _turn("Arboreal Grazer")
    assert (lands, drawn) == (2, 0), (lands, drawn)   # the land drop + Grazer's land


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_amulet_match_single_etb: OK")
