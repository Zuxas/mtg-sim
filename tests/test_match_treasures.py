"""Treasures are spendable mana in a match (#185).

The goldfish cashes every Treasure in at upkeep. The match loop left them on
the battlefield with no way to use them. Now each Treasure the active player
controls at the start of main 1 is one mana of any colour for the turn, spent
after everything else, and it is sacrificed the moment its mana is spent.

Run: python tests/test_match_treasures.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["SIM_DEBUG"] = "1"

from data.card import Card, Tag
from apl.match_apl import MatchAPL
from engine.match_runner import TwoPlayerGameState, _run_end_step, _simple_play_turn


class Spender(MatchAPL):
    """Pays `cost` in main 1 and can make a Treasure."""
    spend = 0
    cost = None
    make = False

    def keep(self, hand, mulligans, on_play):
        return True

    def bottom(self, hand, n):
        return []

    def main_phase(self, gs):
        pass

    def main_phase_match(self, gs, opponent):
        self.seen = gs.mana_pool.total()
        cost = self.cost or ("{%d}" % self.spend if self.spend else None)
        if cost:
            self.paid = gs.pay_mana(cost, max(self.spend, 1))
            self.treasures_after_paying = sum(1 for c in gs.zones.battlefield
                                              if c.name == "Treasure Token")
            self.revolt = gs.revolt_active()
        if self.make:
            gs.make_treasure_token()

    def main_phase2(self, gs):
        pass


def _land():
    c = Card(name="Island", mana_cost="", cmc=0, type_line="Basic Land — Island")
    c.tags = {Tag.LAND}
    return c


def _treasure():
    c = Card(name="Treasure Token", mana_cost="", cmc=0, type_line="Token Artifact — Treasure")
    c.tags = set()
    return c


def _turn(lands, treasures, spend, make=False, cost=None):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.turn = 3
    gs.bf_a = [_land() for _ in range(lands)] + [_treasure() for _ in range(treasures)]
    apl = Spender()
    apl.spend, apl.make, apl.cost = spend, make, cost
    gs.apl_a = gs.apl_b = apl
    with contextlib.redirect_stdout(io.StringIO()):
        _simple_play_turn(gs, "a", apl)
        _run_end_step(gs, "a", "b", apl)
    return gs, apl, sum(1 for c in gs.bf_a if c.name == "Treasure Token")


def test_treasures_count_as_mana():
    _, apl, _ = _turn(lands=2, treasures=2, spend=0)
    assert apl.seen == 4


def test_unneeded_treasures_are_kept():
    gs, _, left = _turn(lands=2, treasures=2, spend=2)      # the lands cover it
    assert left == 2 and not gs.gy_a


def test_only_the_needed_treasures_are_sacrificed():
    gs, _, left = _turn(lands=2, treasures=2, spend=3)
    assert left == 1
    assert not gs.gy_a, "a token does not go to the graveyard"
    _, _, left = _turn(lands=2, treasures=2, spend=4)
    assert left == 0


def test_a_treasure_needed_for_colour_is_spent_even_with_land_mana_left():
    # two Islands and a Treasure, a red spell: the Treasure pays, the Islands stay
    gs, apl, left = _turn(lands=2, treasures=1, spend=0, cost="{R}")
    assert apl.paid and left == 0


def test_it_is_sacrificed_as_the_mana_is_spent_and_counts_for_revolt():
    _, apl, _ = _turn(lands=1, treasures=2, spend=2)
    assert apl.treasures_after_paying == 1, "gone at once, not at end of turn"
    assert apl.revolt
    _, apl, _ = _turn(lands=2, treasures=1, spend=2)
    assert not apl.revolt, "not spent: no revolt"


def test_a_treasure_does_not_pay_a_colourless_pip():
    _, apl, left = _turn(lands=0, treasures=1, spend=0, cost="{C}")
    assert not apl.paid and left == 1


def test_a_treasure_made_this_turn_is_kept_and_usable_next_turn():
    gs, apl, left = _turn(lands=1, treasures=0, spend=1, make=True)
    assert left == 1
    apl.spend, apl.make = 2, False
    with contextlib.redirect_stdout(io.StringIO()):
        _simple_play_turn(gs, "a", apl)
        _run_end_step(gs, "a", "b", apl)
    assert apl.seen == 2 and not any(c.name == "Treasure Token" for c in gs.bf_a)


def test_the_opponents_treasures_are_not_touched():
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.turn = 3
    gs.bf_a, gs.bf_b = [_land()], [_treasure()]
    apl = Spender()
    apl.spend = 1
    gs.apl_a = gs.apl_b = apl
    with contextlib.redirect_stdout(io.StringIO()):
        _simple_play_turn(gs, "a", apl)
        _run_end_step(gs, "a", "b", apl)
    assert apl.seen == 1 and len(gs.bf_b) == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
