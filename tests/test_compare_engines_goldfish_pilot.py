"""tests/test_compare_engines_goldfish_pilot.py -- #139 regression.

dimirmidrange lost its borrowed match APL, so get_match_apl() now returns a
GoldfishAdapter. compare_engines._load used type(apl), and GoldfishAdapter()
cannot be built without its inner pilot: every game crashed on both engines.
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl.match_apl import GoldfishAdapter
from scripts.compare_engines import _load, compare_pair


def main():
    a, b = ("dimirmidrange", _load("dimirmidrange")), \
           ("borosenergylowcurve", _load("borosenergylowcurve"))
    assert a[1] is not None and b[1] is not None
    assert a[1][2] is GoldfishAdapter, a[1][2]
    pilot = a[1][0]()
    assert isinstance(pilot, GoldfishAdapter) and pilot.inner is not None
    row = compare_pair(a, b, n=2, seed=42)
    assert row["runner_crashes"] == row["core_crashes"] == 0, row["first_crash"]
    assert row["adapted"] == "dimirmidrange", row["adapted"]
    print("PASS: compare_engines plays a GoldfishAdapter pilot on both engines")


if __name__ == "__main__":
    main()
