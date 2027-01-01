"""Broodscale Combo: a real list and a pilot that runs the loop.

  python tests/test_broodscale_combo_pilot.py

`broodscale` used to be an invented dork list with a pilot that did not model the combo
(10% wins against Boros Energy). The loop: Basking Broodscale wearing Blade of the Bloodchief,
started by a creature dying or by Adapt.
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import APL_REGISTRY, get_match_apl
from apl import broodscale_combo_match as m
from data.deck import load_deck_from_file
from engine.match_engine import run_match


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class _Card:
    def __init__(self, name, creature=True, token=False):
        self.name = name + (" Token" if token else "")
        self.counters, self._creature, self.tags = 0, creature, set()

    def is_land(self):
        return False

    def has(self, tag):
        return self._creature


class _Pool:
    def __init__(self, n):
        self.n, self.flex = n, 0

    def total(self):
        return self.n + self.flex

    def can_pay(self, cost, cmc):
        return self.total() >= cmc

    def pay(self, cost, cmc):
        self.n -= cmc


class _Zones:
    def __init__(self, battlefield):
        self.battlefield, self.hand = battlefield, []


class _GS:
    def __init__(self, battlefield, mana):
        self.zones, self.mana_pool, self.logs = _Zones(battlefield), _Pool(mana), []

    def _log(self, msg):
        self.logs.append(msg)


def test_loop_starts_from_a_spawn_and_one_mana_to_equip():
    brood, blade = _Card(m.BROODSCALE), _Card(m.BLADE, creature=False)
    spawn = _Card(m.SPAWN)
    gs = _GS([brood, blade, spawn], mana=1)
    assert m.BroodscaleComboMatchAPL()._try_loop(gs, None)
    assert brood.counters >= m.LOOP_COUNTERS and spawn not in gs.zones.battlefield


def test_loop_starts_from_adapt_with_three_mana():
    brood, blade = _Card(m.BROODSCALE), _Card(m.BLADE, creature=False)
    assert not m.BroodscaleComboMatchAPL()._try_loop(_GS([brood, blade], mana=2), None)
    assert m.BroodscaleComboMatchAPL()._try_loop(_GS([brood, blade], mana=3), None)


def test_no_loop_without_the_blade():
    brood, spawn = _Card(m.BROODSCALE), _Card(m.SPAWN)
    assert not m.BroodscaleComboMatchAPL()._try_loop(_GS([brood, spawn], mana=5), None)


def test_registry_and_deck():
    assert APL_REGISTRY["broodscale"][2] == "decks/broodscale_combo_modern.txt"
    main = _quiet(load_deck_from_file, "decks/broodscale_combo_modern.txt")[0]
    assert len(main) == 60
    names = {c.name for c in main}
    assert {m.BROODSCALE, m.BLADE, m.STIRRINGS, m.RUMBLE, m.SAGA, m.KCOMMAND} <= names
    assert type(_quiet(get_match_apl, "broodscale")).__name__ == "BroodscaleComboMatchAPL"


def test_it_wins_games():
    deck = _quiet(load_deck_from_file, "decks/broodscale_combo_modern.txt")[0]
    opp_deck = _quiet(load_deck_from_file, "decks/boros_energy_modern.txt")[0]
    pilot, opp = _quiet(get_match_apl, "broodscale"), _quiet(get_match_apl, "borosenergy")
    games = 80
    wins = sum(_quiet(run_match, pilot, deck, opp, opp_deck, seed=300 + i, on_play=(i % 2 == 0)).winner == "a"
               for i in range(games))
    assert wins / games >= 0.2, "%d of %d" % (wins, games)


if __name__ == "__main__":
    test_loop_starts_from_a_spawn_and_one_mana_to_equip()
    test_loop_starts_from_adapt_with_three_mana()
    test_no_loop_without_the_blade()
    test_registry_and_deck()
    test_it_wins_games()
    print("ok")
