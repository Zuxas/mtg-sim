"""Keywords a card has only "as long as" a condition holds (#140).

Wildfire Wickerfolk (delirium: +1/+1 and trample), Warden of the Inner Sky
(three counters: flying and vigilance) and Bloodghast (haste while an opponent
is at 10 or less) used to carry the keyword always. The engine now sets and
unsets it from the condition.

Run: python tests/test_conditional_keywords.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.game_state import GameState
from engine.keywords import KWTag, tag_keywords

WICKER = ("Haste\nDelirium — This creature gets +1/+1 and has trample as long as there are "
          "four or more card types among cards in your graveyard.")
WARDEN = ("As long as this creature has three or more counters on it, it has flying and "
          "vigilance.")
GHAST = ("This creature can't block.\nThis creature has haste as long as an opponent has 10 "
         "or less life.")


def _creature(name, text, p, t):
    c = Card(name=name, mana_cost="", cmc=2, type_line="Creature", oracle_text=text,
             power=str(p), toughness=str(t))
    c.tags = {Tag.CREATURE} | tag_keywords(c)
    return c


def _gs(*battlefield):
    gs = GameState(mainboard=[], on_play=True)
    gs.zones.battlefield = list(battlefield)
    return gs


def _gy(*type_lines):
    return [Card(name="x", mana_cost="", cmc=1, type_line=t) for t in type_lines]


def test_tagger_leaves_the_conditional_keyword_off():
    assert KWTag.TRAMPLE not in _creature("Wildfire Wickerfolk", WICKER, 3, 2).tags
    assert KWTag.HASTE in _creature("Wildfire Wickerfolk", WICKER, 3, 2).tags, "printed haste stays"
    assert not {KWTag.FLYING, KWTag.VIGILANCE} & _creature("Warden of the Inner Sky", WARDEN, 1, 2).tags
    assert KWTag.HASTE not in _creature("Bloodghast", GHAST, 2, 1).tags


def test_wickerfolk_delirium_on_and_off():
    w = _creature("Wildfire Wickerfolk", WICKER, 3, 2)
    gs = _gs(w)
    gs._check_continuous()
    assert (w.power, w.toughness) == ("3", "2") and KWTag.TRAMPLE not in w.tags
    gs.zones.graveyard = _gy("Land", "Instant", "Sorcery", "Creature")
    gs._check_continuous()
    gs._check_continuous()                      # applied once, not stacked
    assert (w.power, w.toughness) == ("4", "3") and KWTag.TRAMPLE in w.tags
    gs.zones.graveyard = _gy("Land")
    gs._check_continuous()
    assert (w.power, w.toughness) == ("3", "2") and KWTag.TRAMPLE not in w.tags


def test_warden_needs_three_counters():
    w = _creature("Warden of the Inner Sky", WARDEN, 1, 2)
    gs = _gs(w)
    w.counters = 2
    gs._check_continuous()
    assert not {KWTag.FLYING, KWTag.VIGILANCE} & w.tags
    w.counters = 3
    gs._check_continuous()
    assert {KWTag.FLYING, KWTag.VIGILANCE} <= w.tags


def test_bloodghast_haste_follows_opponent_life():
    b = _creature("Bloodghast", GHAST, 2, 1)
    gs = _gs(b)
    gs._check_continuous()
    assert KWTag.HASTE not in b.tags, "goldfish at 20"
    gs.damage_dealt = 10
    gs._check_continuous()
    assert KWTag.HASTE in b.tags, "goldfish at 10"
    gs._match_opp = type("Opp", (), {"life": 14})()
    gs._check_continuous()
    assert KWTag.HASTE not in b.tags, "match opponent gained back above 10"


def test_aven_heartstabber_needs_five_mana_values_in_the_graveyard():
    text = ("Flying\nAs long as there are five or more mana values among cards in your "
            "graveyard, this creature gets +2/+2 and has deathtouch.")
    a = _creature("Aven Heartstabber", text, 1, 1)
    assert KWTag.FLYING in a.tags and KWTag.DEATHTOUCH not in a.tags
    gs = _gs(a)
    yard = [Card(name="x", mana_cost="", cmc=v, type_line="Instant") for v in (0, 1, 1, 2, 3)]
    gs.zones.graveyard = yard
    gs._check_continuous()
    assert a.power == "1" and KWTag.DEATHTOUCH not in a.tags, "four values"
    yard.append(Card(name="x", mana_cost="", cmc=4, type_line="Instant"))
    gs._check_continuous()
    assert (a.power, a.toughness) == ("3", "3") and KWTag.DEATHTOUCH in a.tags
    del yard[0]
    gs._check_continuous()
    assert (a.power, a.toughness) == ("1", "1") and KWTag.DEATHTOUCH not in a.tags


def test_keyword_from_another_source_is_not_taken_away():
    w = _creature("Wildfire Wickerfolk", WICKER, 3, 2)
    w.tags.add(KWTag.TRAMPLE)                   # granted by something else
    gs = _gs(w)
    gs.zones.graveyard = _gy("Land", "Instant", "Sorcery", "Creature")
    gs._check_continuous()
    gs.zones.graveyard = []
    gs._check_continuous()
    assert KWTag.TRAMPLE in w.tags and (w.power, w.toughness) == ("3", "2")


def test_card_that_left_with_the_bonus_on_is_put_right_when_it_returns():
    b = _creature("Bloodghast", GHAST, 2, 1)
    gs = _gs(b)
    gs.damage_dealt = 12
    gs._check_continuous()
    assert KWTag.HASTE in b.tags
    gs.zones.battlefield = []                   # dies with haste on
    gs.zones.graveyard = [b]
    gs._check_continuous()
    assert KWTag.HASTE not in b.tags, "no bonus in the graveyard"
    gs.damage_dealt = 0                         # opponent back above 10
    gs.zones.graveyard, gs.zones.battlefield = [], [b]     # returns
    gs._check_continuous()
    assert KWTag.HASTE not in b.tags

    w = _creature("Wildfire Wickerfolk", WICKER, 3, 2)
    gs = _gs(w)
    gs.zones.graveyard = _gy("Land", "Instant", "Sorcery", "Creature")
    gs._check_continuous()
    gs.zones.battlefield = []
    gs.zones.graveyard = [w] + _gy("Land", "Instant", "Sorcery")
    gs._check_continuous()
    assert (w.power, w.toughness) == ("3", "2"), "printed power in the graveyard"
    gs.zones.graveyard = _gy("Land")            # returns without delirium
    gs.zones.battlefield = [w]
    gs._check_continuous()
    assert (w.power, w.toughness) == ("3", "2") and KWTag.TRAMPLE not in w.tags


def test_combat_start_uses_the_defending_players_life():
    from engine.match_runner import TwoPlayerGameState, _resolve_combat
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.turn = 4
    b = _creature("Bloodghast", GHAST, 2, 1)
    b.summoning_sickness = True
    gs.bf_a = [b]
    gs.life_b = 9
    with contextlib.redirect_stdout(io.StringIO()):
        _resolve_combat(gs, "a")
    assert KWTag.HASTE in b.tags


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
