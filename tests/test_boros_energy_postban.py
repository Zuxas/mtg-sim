"""Boros Energy, the list for the format after the 2026-11-30 bans.

  python tests/test_boros_energy_postban.py

decks/boros_energy_modern.txt is the April 2026 list with four Phlage (banned). The post-ban
list is its own deck file and registry key, so the old one stays for calibration against
2026 results. The new list plays Captain James T. Kirk, which the pilot did not know.
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import APL_REGISTRY, get_match_apl
from apl import boros_energy_match as m
from data.deck import load_deck_from_file

DECK = "decks/boros_energy_postban_modern.txt"


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def test_registry_and_list():
    assert APL_REGISTRY["borosenergypostban"][2] == DECK
    main = _quiet(load_deck_from_file, DECK)[0]
    assert len(main) == 60
    names = {c.name for c in main}
    assert m.PHLAGE not in names, "Phlage is banned"
    assert m.KIRK in names
    assert type(_quiet(get_match_apl, "borosenergypostban")).__name__ == "BorosEnergyMatchAPL"


def test_kirk_makes_an_officer():
    made = []

    class _GS:
        life = 20

        def _make_token(self, *args):
            made.append(args)
            return object()

        def _log(self, msg):
            pass

    pilot = m.BorosEnergyMatchAPL()
    pilot._tokens_entered = 0
    pilot._kirk_trigger(_GS())
    assert len(made) == 1 and made[0][0] == "Officer Token" and made[0][1:3] == ("1", "1")


def test_pilot_names_every_nonland_card_of_the_list():
    import inspect
    src = inspect.getsource(m)
    main = _quiet(load_deck_from_file, DECK)[0]
    unnamed = sorted({c.name for c in main if not c.is_land() and c.name not in src})
    assert not unnamed, "cards the pilot never names: %s" % unnamed


if __name__ == "__main__":
    test_registry_and_list()
    test_kirk_makes_an_officer()
    test_pilot_names_every_nonland_card_of_the_list()
    print("ok")
