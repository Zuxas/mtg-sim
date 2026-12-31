"""Living End is a spell: an opponent holding Counterspell with two Islands counters it,
and an opponent with nothing does not. (It used to resolve with no chance to respond.)

Run: python tests/test_living_end_can_be_countered.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import living_end_postban_match as m       # noqa: E402
from apl import get_match_apl                       # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402


def _setup(with_counter):
    with contextlib.redirect_stdout(io.StringIO()):
        mine, _ = load_deck_from_file("decks/living_end_postban_modern.txt")
        theirs, _ = load_deck_from_file("decks/azorius_chant_postban_modern.txt")
        opp_apl = get_match_apl("azoriuschant")
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp_apl = opp_apl
    pick = lambda pool, name: next(c for c in pool if c.name == name)
    islands = [c for c in theirs if c.name == "Island"][:2]
    opp.zones.battlefield.extend(islands)
    if with_counter:
        opp.zones.hand.append(pick(theirs, "Counterspell"))
    return gs, opp, pick(mine, m.LIVING_END)


def test_counterspell_stops_living_end():
    gs, opp, copy = _setup(True)
    with contextlib.redirect_stdout(io.StringIO()):
        assert m.LivingEndPostbanMatchAPL()._countered(gs, opp, copy)
    assert not opp.zones.hand, "Counterspell was not spent"


def test_no_counter_no_stop():
    gs, opp, copy = _setup(False)
    with contextlib.redirect_stdout(io.StringIO()):
        assert not m.LivingEndPostbanMatchAPL()._countered(gs, opp, copy)


if __name__ == "__main__":
    test_counterspell_stops_living_end()
    test_no_counter_no_stop()
    print("ok")
