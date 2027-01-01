"""Living End (post-ban list) pilot.

1. A landcycler is cycled for {1}: it goes to the graveyard and a land comes to hand.
2. Shardless Agent with creatures in the graveyard: Living End resolves, the graveyard's
   creatures enter the battlefield and the opponent's creatures are sacrificed.
3. With nothing in the graveyard the Agent is held (the older pilot's list no longer
   exists; this one must not fire Living End into an empty graveyard).

Run: python tests/test_living_end_postban_pilot.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import living_end_postban_match as m       # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/living_end_postban_modern.txt"


def _game(hand, yard=(), lands=("Forest", "Island", "Swamp")):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)

    def take(name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    me, opp = GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)
    me.turn = 3
    me.land_played = True
    for n in lands:
        land = take(n)
        land.tapped = False
        me.zones.battlefield.append(land)
    for n in hand:
        me.zones.hand.append(take(n))
    for n in yard:
        me.zones.graveyard.append(take(n))
    me.zones.library.extend(pool)
    return me, opp, take


def test_landcycling():
    me, opp, _take = _game([m.TROLL], lands=("Forest",))
    with contextlib.redirect_stdout(io.StringIO()):
        m.LivingEndPostbanMatchAPL().main_phase_match(me, opp)
    assert any(c.name == m.TROLL for c in me.zones.graveyard)
    assert any(c.is_land() and "swamp" in c.type_line.lower() for c in me.zones.hand)


def test_cascade_brings_the_graveyard_back():
    me, opp, take = _game([m.AGENT], yard=[m.TROLL, m.ENT])
    with contextlib.redirect_stdout(io.StringIO()):
        (blocker,) = [c for c in load_deck_from_file("decks/boros_energy_modern.txt")[0]
                      if c.name == "Guide of Souls"][:1]
    opp.zones.battlefield.append(blocker)
    with contextlib.redirect_stdout(io.StringIO()):
        m.LivingEndPostbanMatchAPL().main_phase_match(me, opp)
    names = [c.name for c in me.zones.battlefield]
    assert m.TROLL in names and m.ENT in names and m.AGENT in names
    assert blocker not in opp.zones.battlefield and blocker in opp.zones.graveyard


def test_agent_is_held_with_an_empty_graveyard():
    me, opp, _take = _game([m.AGENT])
    with contextlib.redirect_stdout(io.StringIO()):
        m.LivingEndPostbanMatchAPL().main_phase_match(me, opp)
    assert any(c.name == m.AGENT for c in me.zones.hand)


if __name__ == "__main__":
    test_landcycling()
    test_cascade_brings_the_graveyard_back()
    test_agent_is_held_with_an_empty_graveyard()
    print("ok")
