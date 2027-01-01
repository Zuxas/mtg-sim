"""Force of Negation and Subtlety can be cast by exiling another blue card.

  python tests/test_pitch_counters.py

Oracle: Force of Negation - "If it's not your turn, you may exile a blue card from your hand
rather than pay this spell's mana cost. Counter target noncreature spell."
Subtlety - "When this creature enters, choose up to one target creature spell or planeswalker
spell ... Evoke - Exile a blue card from your hand."

The counter window knew neither free mode, so with no mana up these cards did nothing, and
Subtlety was treated as able to counter any spell.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Tag
from engine import counter_resolver as cr


class _Card:
    def __init__(self, name, cost="", cmc=0, tags=(), colors=()):
        self.name, self.mana_cost, self.cmc, self._tags, self.colors = name, cost, cmc, set(tags), list(colors)

    def has(self, tag):
        return tag in self._tags

    def is_land(self):
        return False


class _Pool:
    def can_cast(self, cost, cmc):
        return False                      # tapped out

    def total(self):
        return 0

    def add_land(self, *a):
        pass

    def add(self, *a):
        pass


class _Zones:
    def __init__(self, hand):
        self.hand, self.battlefield, self.graveyard, self.exile = list(hand), [], [], []

    def lands_on_battlefield(self):
        return []


class _GS:
    def __init__(self, hand=()):
        self.zones, self.mana_pool = _Zones(hand), _Pool()
        self.spells_cast_this_turn = self.noncreature_spells_this_turn = 0
        self.turn = 3

    def _log(self, msg):
        pass


def _fon():
    return _Card("Force of Negation", "{1}{U}{U}", 3, {Tag.INSTANT}, "U")


def _subtlety():
    return _Card("Subtlety", "{2}{U}{U}", 4, {Tag.CREATURE}, "U")


def test_force_of_negation_pitches_a_blue_card():
    fon, blue = _fon(), _Card("Preordain", "{U}", 1, {Tag.SORCERY}, "U")
    me = _GS([fon, blue])
    spell = _Card("Goblin Bombardment", "{1}{R}", 2, {Tag.ENCHANTMENT}, "R")
    assert cr.try_counter_spell(None, me, _GS(), spell)
    assert blue in me.zones.exile and fon in me.zones.graveyard and not me.zones.hand


def test_no_blue_card_no_free_counter():
    fon, black = _fon(), _Card("Fatal Push", "{B}", 1, {Tag.INSTANT}, "B")
    me = _GS([fon, black])
    spell = _Card("Goblin Bombardment", "{1}{R}", 2, {Tag.ENCHANTMENT}, "R")
    assert not cr.try_counter_spell(None, me, _GS(), spell)
    assert len(me.zones.hand) == 2


def test_force_of_negation_does_not_hit_creatures():
    me = _GS([_fon(), _Card("Preordain", "{U}", 1, {Tag.SORCERY}, "U")])
    spell = _Card("Ajani, Nacatl Pariah", "{1}{W}", 2, {Tag.CREATURE}, "W")
    assert not cr.try_counter_spell(None, me, _GS(), spell)


def test_subtlety_hits_creature_spells_only():
    blue = _Card("Preordain", "{U}", 1, {Tag.SORCERY}, "U")
    me = _GS([_subtlety(), blue])
    assert cr.try_counter_spell(None, me, _GS(), _Card("Ajani, Nacatl Pariah", "{1}{W}", 2, {Tag.CREATURE}, "W"))
    me = _GS([_subtlety(), _Card("Preordain", "{U}", 1, {Tag.SORCERY}, "U")])
    assert not cr.try_counter_spell(None, me, _GS(), _Card("Lightning Bolt", "{R}", 1, {Tag.INSTANT}, "R"))


def test_a_one_drop_is_not_worth_two_cards():
    me = _GS([_subtlety(), _Card("Preordain", "{U}", 1, {Tag.SORCERY}, "U")])
    assert not cr.try_counter_spell(None, me, _GS(), _Card("Guide of Souls", "{W}", 1, {Tag.CREATURE}, "W"))


if __name__ == "__main__":
    test_force_of_negation_pitches_a_blue_card()
    test_no_blue_card_no_free_counter()
    test_force_of_negation_does_not_hit_creatures()
    test_subtlety_hits_creature_spells_only()
    test_a_one_drop_is_not_worth_two_cards()
    print("ok")
