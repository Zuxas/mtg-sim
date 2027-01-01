"""Orcish Bowmasters amasses when it enters.

Oracle: "When this creature enters and whenever an opponent draws a card except the first
one they draw in each of their draw steps, this creature deals 1 damage to any target.
Then amass Orcs 1." The handler dealt the damage and made no Army. (The trigger on an
opponent's extra draws is still not modelled.)

Run: python tests/test_bowmasters_amass.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from data.deck import load_deck_from_file                               # noqa: E402
from engine.card_handlers_verified import _orcish_bowmasters_etb        # noqa: E402
from engine.game_state import GameState                                 # noqa: E402


def test_two_bowmasters_one_army_with_a_counter():
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file("decks/dimir_midrange_postban_modern.txt")
    bows = [c for c in main if c.name == "Orcish Bowmasters"][:2]
    gs = GameState(mainboard=[], on_play=True)
    with contextlib.redirect_stdout(io.StringIO()):
        _orcish_bowmasters_etb(gs, bows[0])
    armies = [c for c in gs.zones.battlefield if c.name == "Orc Army"]
    assert len(armies) == 1
    before = armies[0].counters or 0
    with contextlib.redirect_stdout(io.StringIO()):
        _orcish_bowmasters_etb(gs, bows[1])
    armies = [c for c in gs.zones.battlefield if c.name == "Orc Army"]
    assert len(armies) == 1 and (armies[0].counters or 0) == before + 1


if __name__ == "__main__":
    test_two_bowmasters_one_army_with_a_counter()
    print("ok")
