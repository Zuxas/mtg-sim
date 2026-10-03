"""tests/test_vibrant_outburst_handler.py -- Vibrant Outburst resolves in match play.

Bug (harness IMPERFECTIONS vibrant-outburst-handler-nameerror, found 2026-10-03 by a
strict-mode gauntlet smoke): _vibrant_outburst used Tag.CREATURE without importing
Tag, so every match-play resolution raised NameError; non-strict mode swallowed it
and the card silently did nothing.

Oracle: 'Vibrant Outburst deals 3 damage to any target. Tap up to one target creature.'
Run: python -m pytest tests/test_vibrant_outburst_handler.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card
from engine.card_handlers_verified import _SPELL_HANDLERS
from engine.game_state import GameState


def _creature(name, power):
    return Card(name=name, mana_cost="{1}{G}", cmc=2, type_line="Creature - Beast",
                power=str(power), toughness=str(power))


def _outburst():
    return Card(name="Vibrant Outburst", mana_cost="{U}{R}", cmc=2, type_line="Instant",
                oracle_text="Vibrant Outburst deals 3 damage to any target. "
                            "Tap up to one target creature.")


def test_registered():
    assert "Vibrant Outburst" in _SPELL_HANDLERS


def test_match_play_damages_opponent_and_taps_biggest_creature():
    gs, opp = GameState([], on_play=True), GameState([], on_play=False)
    gs._match_opp = opp
    small, big = _creature("Small", 1), _creature("Big", 5)
    opp.zones.battlefield = [small, big]
    life = opp.life
    _SPELL_HANDLERS["Vibrant Outburst"](gs, _outburst())   # raised NameError before the fix
    assert opp.life == life - 3
    assert big.tapped and not small.tapped


def test_match_play_no_creature():
    gs, opp = GameState([], on_play=True), GameState([], on_play=False)
    gs._match_opp = opp
    opp.zones.battlefield = []
    life = opp.life
    _SPELL_HANDLERS["Vibrant Outburst"](gs, _outburst())
    assert opp.life == life - 3


def test_goldfish_damage():
    gs = GameState([], on_play=True)
    before = getattr(gs, "damage_dealt", 0)
    _SPELL_HANDLERS["Vibrant Outburst"](gs, _outburst())
    assert gs.damage_dealt == before + 3
