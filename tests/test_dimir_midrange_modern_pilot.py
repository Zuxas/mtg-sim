"""Dimir Midrange (Modern) has its own match pilot, and it keeps normal hands.

  python tests/test_dimir_midrange_modern_pilot.py

The registry used to point `dimirmidrange` at the Izzet Murktide pilot. Its keep() wanted
Ragavan, Dragon's Rage Channeler or Murktide Regent, none of which the Dimir list plays, so
the deck mulliganed to four cards every game (2.1 mulligans a game).
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import get_match_apl
from data.deck import load_deck_from_file
from engine.game_state import GameState
from engine.match_engine import run_match

DECK = "decks/dimir_midrange_modern.txt"


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def test_registry_points_at_the_dimir_pilot():
    for key in ("dimirmidrange", "dimir"):
        pilot = _quiet(get_match_apl, key)
        assert type(pilot).__name__ == "DimirMidrangeModernMatchAPL", (key, type(pilot).__name__)


def test_pilot_names_only_cards_the_deck_plays():
    import apl.dimir_midrange_modern_match as m
    main = {c.name for c in _quiet(load_deck_from_file, DECK)[0]}
    named = m.COUNTERS | {m.PUSH, m.EDICT} | set(m.FLASH_PLAYS) | {m.PEST_CONTROL, m.WAN_SHI_TONG, m.KAITO, m.REVELATION}
    assert named <= main, "pilot names cards the deck does not play: %s" % sorted(named - main)


def test_post_ban_list_is_known():
    """The list after the 2026-11-30 bans is a Psychic Frog deck; the pilot names its cards."""
    import inspect
    import apl.dimir_midrange_modern_match as m
    from apl import APL_REGISTRY
    deck = "decks/dimir_midrange_postban_modern.txt"
    assert APL_REGISTRY["dimirmidrangepostban"][2] == deck
    main = _quiet(load_deck_from_file, deck)[0]
    assert len(main) == 60
    src = inspect.getsource(m)
    unnamed = sorted({c.name for c in main if not c.is_land() and c.name not in src})
    assert not unnamed, "cards the pilot never names: %s" % unnamed


def test_it_does_not_mulligan_to_four():
    deck = _quiet(load_deck_from_file, DECK)[0]
    opp_deck = _quiet(load_deck_from_file, "decks/boros_energy_modern.txt")[0]
    pilot, opp = _quiet(get_match_apl, "dimirmidrange"), _quiet(get_match_apl, "borosenergy")
    games = 60
    mulls = sum(_quiet(run_match, pilot, deck, opp, opp_deck, seed=900 + i, on_play=(i % 2 == 0)).mulligans_a
                for i in range(games))
    assert mulls / games < 0.6, "%.2f mulligans a game" % (mulls / games)


def test_last_cast_countered_defaults_to_false():
    assert GameState.last_cast_countered is False


if __name__ == "__main__":
    test_registry_points_at_the_dimir_pilot()
    test_pilot_names_only_cards_the_deck_plays()
    test_post_ban_list_is_known()
    test_it_does_not_mulligan_to_four()
    test_last_cast_countered_defaults_to_false()
    print("ok")
