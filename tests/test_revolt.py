"""Fatal Push: mana value 2 or less, 4 or less only with revolt (#118).

Revolt = a permanent left the battlefield under your control this turn.
A per-player flag, set when a fetch land is sacrificed or a creature dies
in combat, cleared in the cleanup step.

Run: python tests/test_revolt.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.card_handlers_verified import _fatal_push_spell
from engine.game_state import GameState


def _creature(name, cmc):
    c = Card(name=name, mana_cost="", cmc=cmc, type_line="Creature - Bear", power="2", toughness="2")
    c.tags = {Tag.CREATURE}
    return c


def _land(name, type_line="Land"):
    c = Card(name=name, mana_cost="", cmc=0, type_line=type_line)
    c.tags = {Tag.LAND}
    return c


def _pair(*opp_creatures):
    with contextlib.redirect_stdout(io.StringIO()):
        me, opp = GameState([]), GameState([])
    opp.zones.battlefield = list(opp_creatures)
    me._match_opp = opp
    return me, opp


def _push(me):
    with contextlib.redirect_stdout(io.StringIO()):
        _fatal_push_spell(me, None)


def test_without_revolt_only_two_or_less_dies():
    four, two = _creature("Four-Drop", 4), _creature("Two-Drop", 2)
    me, opp = _pair(four, two)
    assert not me.revolt_active()
    _push(me)
    assert four in opp.zones.battlefield and two in opp.zones.graveyard


def test_a_cracked_fetch_turns_revolt_on():
    four = _creature("Four-Drop", 4)
    me, opp = _pair(four)
    fetch = _land("Polluted Delta")
    me.zones.hand = [fetch]
    me.zones.library = [_land("Island", "Basic Land - Island"), _land("Swamp", "Basic Land - Swamp")]
    with contextlib.redirect_stdout(io.StringIO()):
        assert me.play_land(fetch)
    assert me.revolt_active()
    _push(me)
    assert four in opp.zones.graveyard


def test_revolt_ends_at_cleanup():
    me, opp = _pair(_creature("Four-Drop", 4))
    me.permanent_left()
    assert me.revolt_active()
    me._cleanup_step()
    assert not me.revolt_active()
    _push(me)
    assert len(opp.zones.battlefield) == 1          # next turn: the four-drop lives


def test_the_opponents_losses_do_not_count():
    me, opp = _pair(_creature("Four-Drop", 4))
    opp.permanent_left()
    assert opp.revolt_active() and not me.revolt_active()


def test_five_drops_never_die_to_it():
    five = _creature("Five-Drop", 5)
    me, opp = _pair(five)
    me.permanent_left()
    _push(me)
    assert five in opp.zones.battlefield


def test_revolt_survives_the_card_leaving_the_graveyard():
    # the fetch that turned revolt on is exiled from the graveyard (delve, escape)
    me, opp = _pair(_creature("Four-Drop", 4))
    fetch = _land("Polluted Delta")
    me.zones.hand = [fetch]
    me.zones.library = [_land("Swamp", "Basic Land - Swamp")]
    with contextlib.redirect_stdout(io.StringIO()):
        assert me.play_land(fetch)
    me.zones.graveyard.remove(fetch)
    assert me.revolt_active()


def test_match_flag_is_per_player_and_cleared_at_cleanup():
    from engine.match_runner import TwoPlayerGameState, _cleanup_step, _board_view
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    assert not _board_view(gs, "a").revolt_active()
    gs.revolt_a = True                               # as a combat death sets it
    assert _board_view(gs, "a").revolt_active() and not _board_view(gs, "b").revolt_active()
    _cleanup_step(gs)
    assert not _board_view(gs, "a").revolt_active()


def test_a_combat_death_in_the_match_loop_sets_it():
    import inspect
    from engine import match_runner
    src = inspect.getsource(match_runner)
    # every combat death goes through engine.zones.dies and sets revolt
    assert src.count("dies(gs.bf_a, gs.gy_a, c)") == src.count("gs.revolt_a = True") == 3
    assert src.count("dies(gs.bf_b, gs.gy_b, c)") == src.count("gs.revolt_b = True") == 2


def test_a_fetch_cracked_in_a_match_main_phase_carries_to_the_next_phase():
    from apl.match_apl import MatchAPL
    from engine.match_runner import TwoPlayerGameState, _simple_play_turn, _board_view

    class Fetcher(MatchAPL):
        def keep(self, hand, mulligans, on_play):
            return True

        def bottom(self, hand, n):
            return []

        def main_phase(self, gs):
            pass

        def main_phase_match(self, gs, opponent):
            gs.play_land(next(c for c in gs.zones.hand if c.is_land()))

    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
        gs.turn = 2
        gs.hand_a = [_land("Polluted Delta")]
        gs.lib_a = [_land("Swamp", "Basic Land - Swamp")]
        apl = gs.apl_a = gs.apl_b = Fetcher()
        _simple_play_turn(gs, "a", apl)
    assert gs.revolt_a and not gs.revolt_b
    assert _board_view(gs, "a").revolt_active()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_revolt: OK")
