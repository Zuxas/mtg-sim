"""tests/test_countered_spell_zone.py -- a countered spell leaves its caster's hand.

Bug (harness IMPERFECTIONS countered-spell-stays-in-hand, found 2026-10-03 by the
match-play zone tracer): GameState.cast_spell's LEGACY counter window appended the
countered card to the graveyard without removing it from hand, so the same Card
object sat in hand AND graveyard and could be cast again for free.

Run: python -m pytest tests/test_countered_spell_zone.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine.counter_resolver as counter_resolver
from data.card import Card
from engine.game_state import GameState


def _threat():
    return Card(name="Test Threat", mana_cost="{2}{B}{B}", cmc=4,
                type_line="Creature - Demon", power="4", toughness="5")


def _sorcery():
    return Card(name="Test Sorcery", mana_cost="{1}{R}", cmc=2,
                type_line="Sorcery", oracle_text="Draw a card.")


class _OppAPL:
    WANTS_PRIORITY_STACK = False   # force the legacy counter window


def _caster_with(card):
    gs = GameState([], on_play=True)
    gs.zones.hand = [card]
    gs.zones.graveyard = []
    gs.zones.battlefield = []
    gs.turn = 3
    for color, amt in {"B": 2, "R": 2, "C": 2}.items():
        gs.mana_pool.add(color, amt)
    opp = GameState([], on_play=False)
    gs._match_opp, gs._match_opp_apl = opp, _OppAPL()
    return gs


def _count(zone, card):
    return sum(1 for c in zone if c is card)


def _cast_countered(monkeypatch, card):
    monkeypatch.setattr(counter_resolver, "try_counter_spell", lambda *a, **k: True)
    gs = _caster_with(card)
    assert gs.cast_spell(card) is True
    return gs


def test_countered_creature_leaves_hand(monkeypatch):
    card = _threat()
    gs = _cast_countered(monkeypatch, card)
    assert _count(gs.zones.hand, card) == 0, "countered spell is still in hand"
    assert _count(gs.zones.graveyard, card) == 1
    assert _count(gs.zones.battlefield, card) == 0


def test_countered_sorcery_leaves_hand(monkeypatch):
    card = _sorcery()
    gs = _cast_countered(monkeypatch, card)
    assert _count(gs.zones.hand, card) == 0
    assert _count(gs.zones.graveyard, card) == 1


def test_countered_spell_cannot_be_recast(monkeypatch):
    card = _threat()
    gs = _cast_countered(monkeypatch, card)
    for color, amt in {"B": 2, "C": 2}.items():
        gs.mana_pool.add(color, amt)
    assert gs.cast_spell(card) is False   # not in hand any more


def test_uncountered_spell_unchanged(monkeypatch):
    monkeypatch.setattr(counter_resolver, "try_counter_spell", lambda *a, **k: False)
    card = _threat()
    gs = _caster_with(card)
    assert gs.cast_spell(card) is True
    assert _count(gs.zones.hand, card) == 0 and _count(gs.zones.battlefield, card) == 1
