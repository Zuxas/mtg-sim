"""Goryo's pilot and the cleanup discard.

1. With eight cards the pilot chooses what goes: a reanimation target, not a land (the
   engine used to throw away the cheapest card).
2. With eight cards, Goryo's Vengeance and a target in hand and no other way to bin it,
   the pilot keeps its land so the cleanup step does the discarding.

Run: python tests/test_goryos_discards_target.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import goryos_match as m                   # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/goryos_vengeance_modern.txt"


def _hand(names):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)
    gs = GameState(mainboard=[], on_play=True)
    for n in names:
        c = next(x for x in pool if x.name == n)
        pool.remove(c)
        gs.zones.hand.append(c)
    for n in ("Plains", "Swamp"):
        c = next(x for x in pool if x.name == n)
        pool.remove(c)
        gs.zones.battlefield.append(c)
    return gs


EIGHT = [m.ATRAXA, m.GORYOS, m.EPHEMERATE, m.SOLITUDE, "Island", "Force of Negation",
         "Spell Snare", "Teferi, Time Raveler"]


def test_discards_the_target():
    gs = _hand(EIGHT)
    picks = m.GoryosMatchAPL().choose_discards(gs, 1)
    assert [c.name for c in picks] == [m.ATRAXA], [c.name for c in picks]
    assert len(gs.zones.hand) == 8, "the hand must be left as it was"


def test_holds_the_land_at_eight_cards():
    gs = _hand(EIGHT)
    pilot = m.GoryosMatchAPL()
    with contextlib.redirect_stdout(io.StringIO()):
        pilot._play_land_if_able(gs)
    assert any(c.name == "Island" for c in gs.zones.hand), "the land was played"
    gs.zones.hand.pop()                              # seven cards: play the land as usual
    with contextlib.redirect_stdout(io.StringIO()):
        pilot._play_land_if_able(gs)
    assert not any(c.name == "Island" for c in gs.zones.hand), "the land was held with seven cards"


if __name__ == "__main__":
    test_discards_the_target()
    test_holds_the_land_at_eight_cards()
    print("ok")
