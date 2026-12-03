"""The match loop does the end-of-turn bookkeeping the goldfish turn does.

match_runner never called GameState._end(), so in a match an "until end of
turn" pump stayed on for the rest of the game and a permanent cast for its
impending cost kept its starting time counters forever.

Run: python tests/test_match_end_of_turn.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.match_runner import (TwoPlayerGameState, _can_fight, _cleanup_step,
                                 _end_step_triggers, _run_end_step)


def _card(name, type_line, power=None, toughness=None, tags=()):
    c = Card(name=name, mana_cost="", cmc=0, type_line=type_line,
             power=power, toughness=toughness)
    c.tags = set(tags)
    return c


def _gs(bf_a, bf_b=()):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.bf_a, gs.bf_b = list(bf_a), list(bf_b)
    return gs


def test_impending_ticks_down_and_the_permanent_becomes_a_creature():
    overlord = _card("Overlord of the Balemurk", "Enchantment Creature - Avatar Horror", "5", "5")
    overlord._impending_creature, overlord.time_counters = True, 2   # as cast_spell_impending leaves it
    gs = _gs([overlord])
    assert not _can_fight(overlord)
    _end_step_triggers(gs, "a")
    assert overlord.time_counters == 1 and not _can_fight(overlord)
    _end_step_triggers(gs, "a")
    assert overlord.time_counters == 0 and Tag.CREATURE in overlord.tags and _can_fight(overlord)


def test_a_recast_impending_card_is_a_creature_again():
    # Cast for impending, bounced with counters still on it, cast normally:
    # a new object, so a creature at once, not an enchantment that cannot fight.
    import contextlib, io
    from engine.game_state import GameState
    from engine.match_runner import _can_fight
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
    overlord = _card("Overlord of the Hauntwoods", "Enchantment Creature - Avatar Horror",
                     "6", "5", set())
    overlord._impending_creature, overlord.time_counters = True, 3   # as cast_impending leaves it
    assert not _can_fight(overlord)
    gs.zones.hand = [overlord]                                       # bounced
    gs.zones.play_from_hand(overlord)
    assert overlord.has(Tag.CREATURE) and overlord.time_counters == 0 and _can_fight(overlord)


def test_only_the_active_players_permanents_tick():
    mine = _card("Overlord of the Balemurk", "Enchantment Creature - Avatar Horror", "5", "5")
    theirs = _card("Overlord of the Hauntwoods", "Enchantment Creature - Avatar Horror", "6", "5")
    for c in (mine, theirs):
        c._impending_creature, c.time_counters = True, 3
    gs = _gs([mine], [theirs])
    _end_step_triggers(gs, "a")
    assert (mine.time_counters, theirs.time_counters) == (2, 3)


def _pumped_bear():
    from engine.card_handlers_verified import _pump_eot
    bear = _card("Bear", "Creature - Bear", "2", "2", {Tag.CREATURE})
    _pump_eot(bear, 3)
    return bear


def test_pump_survives_the_end_step_and_ends_in_cleanup():
    bear = _pumped_bear()
    gs = _gs([bear])
    _end_step_triggers(gs, "a")
    assert bear.effective_power() == 5          # still on in the reactive window
    _cleanup_step(gs)
    assert bear.effective_power() == 2


def test_cleanup_covers_the_opponents_battlefield():
    theirs = _pumped_bear()                     # pumped during my turn
    gs = _gs([], [theirs])
    _cleanup_step(gs)
    assert theirs.effective_power() == 2


def test_whole_end_step_in_order():
    overlord = _card("Overlord of the Balemurk", "Enchantment Creature - Avatar Horror", "5", "5")
    overlord._impending_creature, overlord.time_counters = True, 1
    mine, theirs = _pumped_bear(), _pumped_bear()
    their_overlord = _card("Overlord of the Hauntwoods", "Enchantment Creature - Avatar Horror", "6", "5")
    their_overlord._impending_creature, their_overlord.time_counters = True, 4
    gs = _gs([overlord, mine], [theirs, their_overlord])
    _run_end_step(gs, "a", "b", None)
    assert _can_fight(overlord) and their_overlord.time_counters == 4
    assert mine.effective_power() == 2 and theirs.effective_power() == 2


def test_mightform_harmonizer_doubling_ends_at_cleanup():
    # "double the power of target creature you control until end of turn"
    from engine.card_effects import on_landfall
    from engine.match_runner import _board_view
    harmonizer = _card("Mightform Harmonizer", "Creature - Insect Druid", "4", "4", {Tag.CREATURE})
    bear = _card("Bear", "Creature - Bear", "3", "3", {Tag.CREATURE})
    bear.counters = 2                            # two real +1/+1 counters: a 5/5
    gs = _gs([harmonizer, bear])
    view = _board_view(gs, "a")
    on_landfall(view)
    on_landfall(view)                            # two lands in one turn: 5 -> 10 -> 20
    assert bear.effective_power() == 20
    _cleanup_step(gs)
    assert bear.effective_power() == 5           # was 20 for the rest of the game
    assert bear.counters == 2                    # the real counters stay


def test_mightform_harmonizer_can_double_itself():
    # "target creature you control" includes the Harmonizer
    from engine.card_effects import on_landfall
    from engine.match_runner import _board_view
    harmonizer = _card("Mightform Harmonizer", "Creature - Insect Druid", "4", "4", {Tag.CREATURE})
    gs = _gs([harmonizer])
    on_landfall(_board_view(gs, "a"))
    assert harmonizer.effective_power() == 8
    _cleanup_step(gs)
    assert harmonizer.effective_power() == 4


if __name__ == "__main__":
    test_impending_ticks_down_and_the_permanent_becomes_a_creature()
    test_a_recast_impending_card_is_a_creature_again()
    test_only_the_active_players_permanents_tick()
    test_pump_survives_the_end_step_and_ends_in_cleanup()
    test_cleanup_covers_the_opponents_battlefield()
    test_whole_end_step_in_order()
    test_mightform_harmonizer_doubling_ends_at_cleanup()
    test_mightform_harmonizer_can_double_itself()
    print("test_match_end_of_turn: OK")
