"""The match loop runs the active player's upkeep (#184).

GameState._upkeep() was only called by the goldfish turn loop, so in a match
Sagas never advanced, Aether Vial got no counters, Delver of Secrets never
flipped and Dragon's Rage Channeler never reached delirium.

Run: python tests/test_match_upkeep.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["SIM_DEBUG"] = "1"          # an upkeep that raises must fail the test

from data.card import Card, Tag
from apl.match_apl import MatchAPL
from engine.keywords import KWTag
from engine.match_runner import TwoPlayerGameState, _run_post_combat_phase, _simple_play_turn


class Idle(MatchAPL):
    """Does nothing; records what its main phase saw."""
    def keep(self, hand, mulligans, on_play):
        return True

    def bottom(self, hand, n):
        return []

    def main_phase(self, gs):
        pass

    def main_phase_match(self, gs, opponent):
        self.mana = gs.mana_pool.total()
        self.opp_revolt = opponent.revolt_active()

    def main_phase2(self, gs):
        pass


def _card(name, type_line, **kw):
    c = Card(name=name, mana_cost="", cmc=1, type_line=type_line, **kw)
    c.tags = {Tag.CREATURE} if "Creature" in type_line else set()
    return c


def _match(battlefield, graveyard=(), library=()):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.turn = 3
    gs.bf_a, gs.gy_a, gs.lib_a = list(battlefield), list(graveyard), list(library)
    gs.apl_a = gs.apl_b = Idle()
    return gs


def _turn(gs, player="a"):
    with contextlib.redirect_stdout(io.StringIO()):
        _simple_play_turn(gs, player, gs.apl_a)


def test_dragons_rage_channeler_reaches_delirium():
    drc = _card("Dragon's Rage Channeler", "Creature - Human Shaman", power="1", toughness="1")
    four_types = [_card("a", "Instant"), _card("b", "Sorcery"), _card("c", "Land"), _card("d", "Artifact")]
    gs = _match([drc], graveyard=four_types[:3])
    _turn(gs)
    assert (drc.power, drc.toughness) == ("1", "1")           # three types: not yet
    gs.gy_a.append(four_types[3])
    _turn(gs)
    assert (drc.power, drc.toughness) == ("3", "3") and KWTag.FLYING in drc.tags


def test_delirium_switches_off_again():
    drc = _card("Dragon's Rage Channeler", "Creature - Human Shaman", power="1", toughness="1")
    yard = [_card("a", "Instant"), _card("b", "Sorcery"), _card("c", "Land"), _card("d", "Artifact")]
    gs = _match([drc], graveyard=yard)
    _turn(gs)
    assert drc.power == "3" and KWTag.FLYING in drc.tags
    gs.gy_a.remove(yard[3])                                    # graveyard hate, delve, escape
    _turn(gs)
    assert (drc.power, drc.toughness) == ("1", "1") and KWTag.FLYING not in drc.tags


def test_an_artifact_creature_counts_as_two_types():
    from engine.game_state import GameState
    with contextlib.redirect_stdout(io.StringIO()):
        g = GameState([])
    g.zones.graveyard = [_card("a", "Artifact Creature - Construct"), _card("b", "Instant"),
                         _card("c", "Basic Land - Island")]
    assert g.card_types_in_graveyard() == 4


def test_the_tagger_does_not_give_the_channeler_flying():
    from engine.keywords import get_keywords
    drc = _card("Dragon's Rage Channeler", "Creature - Human Shaman", power="1", toughness="1",
                oracle_text="Whenever you cast a noncreature spell, surveil 1.\nDelirium — As long as "
                "there are four or more card types among cards in your graveyard, this creature gets "
                "+2/+2, has flying, and attacks each combat if able.")
    assert KWTag.FLYING not in get_keywords(drc)


def test_delver_flips():
    delver = _card("Delver of Secrets", "Creature - Human Wizard", power="1", toughness="1")
    gs = _match([delver], library=[_card(f"s{i}", "Instant") for i in range(6)])
    _turn(gs)
    assert (delver.power, delver.toughness) == ("3", "2") and KWTag.FLYING in delver.tags


def test_aether_vial_gets_one_counter_a_turn_not_one_a_phase():
    vial = _card("Aether Vial", "Artifact")
    gs = _match([vial])
    _turn(gs)
    with contextlib.redirect_stdout(io.StringIO()):
        _run_post_combat_phase(gs, "a", gs.apl_a)             # main 2: no second upkeep
    assert vial.counters == 1
    _turn(gs)
    assert vial.counters == 2


def test_treasures_are_not_cashed_in_at_upkeep_in_a_match():
    # the goldfish sacrifices every Treasure at upkeep; a match must not
    treasure = _card("Treasure Token", "Token Artifact - Treasure")
    gs = _match([treasure])
    _turn(gs)
    assert treasure in gs.bf_a
    assert gs.apl_a.mana == 1, "it counts as mana for the turn (tests/test_match_treasures.py)"


def test_the_goldfish_still_cashes_treasures_in():
    from engine.game_state import GameState
    with contextlib.redirect_stdout(io.StringIO()):
        g = GameState([])
        treasure = _card("Treasure Token", "Token Artifact - Treasure")
        g.zones.battlefield = [treasure]
        g._upkeep()
    assert treasure not in g.zones.battlefield and g.mana_pool.total() == 1


def test_delirium_is_checked_again_as_combat_starts():
    # the fourth card type arrives during the main phase, after upkeep
    from engine.match_runner import _resolve_combat
    drc = _card("Dragon's Rage Channeler", "Creature - Human Shaman", power="1", toughness="1")
    gs = _match([drc], graveyard=[_card("a", "Instant"), _card("b", "Sorcery"), _card("c", "Land")])
    _turn(gs)
    assert drc.power == "1"
    gs.gy_a.append(_card("d", "Artifact"))
    with contextlib.redirect_stdout(io.StringIO()):
        _resolve_combat(gs, "a")
    assert (drc.power, drc.toughness) == ("3", "3") and KWTag.FLYING in drc.tags


def test_only_the_active_player_has_an_upkeep():
    vial_a, vial_b = _card("Aether Vial", "Artifact"), _card("Aether Vial", "Artifact")
    gs = _match([vial_a])
    gs.bf_b = [vial_b]
    _turn(gs, "a")
    assert (vial_a.counters, vial_b.counters) == (1, 0)
    _turn(gs, "b")
    assert (vial_a.counters, vial_b.counters) == (1, 1)


def test_the_opponents_view_carries_the_opponents_revolt_flag():
    # the view built for the non-active player read the active player's flag
    gs = _match([])
    gs.revolt_a, gs.revolt_b = True, False
    _turn(gs, "a")
    assert gs.apl_a.opp_revolt is False
    gs.revolt_a, gs.revolt_b = False, True
    _turn(gs, "a")
    assert gs.apl_a.opp_revolt is True


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_match_upkeep: OK")
