"""Trinisphere: "each spell that would cost less than three mana to cast costs three".
It was a log line. The mana pool now has a cost floor (ManaPool.min_cost), applied after
cost reductions.

Run: python tests/test_trinisphere_floor.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from engine.mana import ManaPool                    # noqa: E402


def _pool(r=0, c=0, floor=3):
    p = ManaPool()
    p.R, p.C, p.min_cost = r, c, floor
    return p


def test_one_drop_costs_three():
    assert not _pool(r=1, c=1).can_cast("{R}", 1)
    p = _pool(r=1, c=2)
    assert p.pay("{R}", 1) and p.total() == 0


def test_free_spell_costs_three():
    assert not _pool(c=2).can_cast("{0}", 0)
    assert _pool(c=3).can_cast("{0}", 0)


def test_three_drop_is_unchanged():
    p = _pool(r=1, c=2)
    assert p.pay("{2}{R}", 3) and p.total() == 0
    p = _pool(r=1, c=4)
    assert p.pay("{4}{R}", 5) and p.total() == 0


def test_floor_comes_after_a_cost_reduction():
    p = _pool(c=3)
    p.cost_reduction = 4                 # a four-mana artifact with affinity for four
    assert p.pay("{4}", 4) and p.total() == 0, p.total()
    p = _pool(c=2)
    p.cost_reduction = 4
    assert not p.can_cast("{4}", 4)


def test_no_floor_no_change():
    p = _pool(r=1, floor=0)
    assert p.pay("{R}", 1) and p.total() == 0


if __name__ == "__main__":
    test_one_drop_costs_three()
    test_free_spell_costs_three()
    test_three_drop_is_unchanged()
    test_floor_comes_after_a_cost_reduction()
    test_no_floor_no_change()
    print("ok")
