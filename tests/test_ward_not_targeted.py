"""Pilots that resolve their own removal leave a warded creature alone.

Nothing in the engine charges a ward cost, so Kappa Cannoneer (ward {4}) was exiled by a
free Solitude or a one-mana removal spell as if it had no ward.

Run: python tests/test_ward_not_targeted.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import esper_blink_match as blink         # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402
from engine.match_state import has_ward             # noqa: E402


def _cards(path, *names):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(path)
    return [next(c for c in main if c.name == n) for n in names]


def test_has_ward_reads_the_card():
    kappa, emry = _cards("decks/izzet_affinity_modern.txt", "Kappa Cannoneer",
                         "Emry, Lurker of the Loch")
    assert has_ward(kappa) and not has_ward(emry)


def test_solitude_skips_the_warded_creature():
    kappa, emry = _cards("decks/izzet_affinity_modern.txt", "Kappa Cannoneer",
                         "Emry, Lurker of the Loch")
    solitude, spare = _cards("decks/esper_blink_modern.txt", "Solitude", "Flickerwisp")
    me, opp = GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)
    me.zones.hand.extend([solitude, spare])
    opp.zones.battlefield.extend([kappa, emry])
    with contextlib.redirect_stdout(io.StringIO()):
        blink.EsperBlinkMatchAPL()._try_solitude_pitch(me, opp)
    assert kappa in opp.zones.battlefield, "ward {4}: not a target for a free spell"
    assert emry in opp.zones.exile


if __name__ == "__main__":
    test_has_ward_reads_the_card()
    test_solitude_skips_the_warded_creature()
    print("ok")
