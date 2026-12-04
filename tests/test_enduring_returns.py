"""The Enduring cycle: dies as a creature, comes back as an enchantment (#191)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
from engine.match_runner import _can_block, _can_fight
from engine.zones import Zones, dies, leave_battlefield

TEXT = ("Flash\nWhenever a creature you control deals combat damage to a player, draw a card.\n"
        "When Enduring Curiosity dies, if it was a creature, return it to the battlefield "
        "under its owner's control. It's an enchantment. (It's not a creature.)")


def _curiosity():
    c = Card(name="Enduring Curiosity", mana_cost="{2}{U}{U}", cmc=4,
             type_line="Enchantment Creature - Cat Glimmer", oracle_text=TEXT,
             power="4", toughness="3", colors=["U"])
    c.tags.add(Tag.CREATURE)
    return c


def _gs(*cards):
    gs = GameState.__new__(GameState)
    gs.zones = Zones([])
    gs.zones.battlefield.extend(cards)
    gs.revolt_this_turn = False
    return gs


def test_it_dies_and_returns_as_a_non_creature_enchantment():
    cat = _curiosity()
    gs = _gs(cat)
    leave_battlefield(gs, cat)
    assert gs.zones.battlefield == [cat] and gs.zones.graveyard == []
    assert cat.type_line == "Enchantment" and Tag.CREATURE not in cat.tags
    assert not _can_fight(cat) and not _can_block(cat)
    assert gs.revolt_this_turn                       # it did leave the battlefield


def test_it_returns_as_a_new_object_without_its_old_state():
    cat = _curiosity()
    cat.counters = 2
    cat.tapped = True
    cat.tapped_from_attack = True          # the kind of marker effects hang on a card
    cat._warden_on = True
    gs = _gs(cat)
    leave_battlefield(gs, cat)
    assert cat.counters == 0 and not cat.tapped
    assert not hasattr(cat, "tapped_from_attack") and not hasattr(cat, "_warden_on")
    assert cat.name == "Enduring Curiosity" and cat.oracle_text == TEXT


def test_a_token_copy_does_not_return():
    copy = _curiosity()
    copy.type_line = "Token Enchantment Creature - Cat Glimmer"
    gs = _gs(copy)
    leave_battlefield(gs, copy)
    assert gs.zones.battlefield == [] and gs.zones.graveyard == []


def test_the_second_death_is_final():
    cat = _curiosity()
    gs = _gs(cat)
    leave_battlefield(gs, cat)
    leave_battlefield(gs, cat)                       # destroyed as an enchantment
    assert gs.zones.battlefield == [] and gs.zones.graveyard == [cat]


def test_exile_and_bounce_do_not_return_it():
    for zone in ("exile", "hand"):
        cat = _curiosity()
        gs = _gs(cat)
        leave_battlefield(gs, cat, zone)
        assert gs.zones.battlefield == [] and getattr(gs.zones, zone) == [cat]
        assert Tag.CREATURE in cat.tags


def test_runner_combat_deaths_use_the_same_function():
    cat = _curiosity()
    bf, gy = [cat], []
    dies(bf, gy, cat)
    assert bf == [cat] and gy == [] and cat.type_line == "Enchantment"
    import inspect
    from engine import match_runner
    assert "gy_a.append(c)" not in inspect.getsource(match_runner)
    assert "dies(gs.bf_a, gs.gy_a, c)" in inspect.getsource(match_runner)


def test_runner_each_curiosity_draws_per_creature_that_hit():
    import contextlib, io
    from apl.match_apl import MatchAPL
    from engine.match_runner import MatchResult, TwoPlayerGameState, _run_player_turn

    class Idle(MatchAPL):
        name = "Idle"
        def keep(self, hand, mulligans, on_play): return True
        def bottom(self, hand, n): return []
        def main_phase(self, gs): pass
        def main_phase_match(self, gs, opp): pass

    def hand_growth(curiosities):
        with contextlib.redirect_stdout(io.StringIO()):
            gs = TwoPlayerGameState([], [])
        gs.turn = 3
        for _ in range(2):
            g = Card(name="Goblin", mana_cost="", cmc=1, type_line="Creature - Goblin",
                     oracle_text="", power="1", toughness="1", colors=[])
            g.tags.add(Tag.CREATURE)
            gs.bf_a.append(g)
        for _ in range(curiosities):
            cat = _curiosity()
            bf = [cat]; dies(bf, [], cat)             # died once: now an enchantment
            gs.bf_a.append(cat)
        gs.lib_a = [Card(name="Island", mana_cost="", cmc=0, type_line="Basic Land - Island",
                         oracle_text="", colors=[]) for _ in range(12)]
        gs.apl_a = gs.apl_b = Idle()
        before = len(gs.hand_a)
        with contextlib.redirect_stdout(io.StringIO()):
            _run_player_turn(gs, "a", Idle(), True, MatchResult(), 3)
        return len(gs.hand_a) - before

    assert hand_growth(1) == 2
    assert hand_growth(2) == 4


def test_ordinary_creature_just_dies():
    bear = Card(name="Bear", mana_cost="", cmc=2, type_line="Creature - Bear",
                oracle_text="", power="2", toughness="2", colors=[])
    bear.tags.add(Tag.CREATURE)
    gs = _gs(bear)
    leave_battlefield(gs, bear)
    assert gs.zones.battlefield == [] and gs.zones.graveyard == [bear]


if __name__ == "__main__":
    test_it_dies_and_returns_as_a_non_creature_enchantment()
    test_it_returns_as_a_new_object_without_its_old_state()
    test_a_token_copy_does_not_return()
    test_the_second_death_is_final()
    test_exile_and_bounce_do_not_return_it()
    test_runner_combat_deaths_use_the_same_function()
    test_runner_each_curiosity_draws_per_creature_that_hit()
    test_ordinary_creature_just_dies()
    print("ok")
