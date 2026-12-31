"""Chalice of the Void counters spells.

Oracle: "This artifact enters with X charge counters on it. Whenever a player casts a
spell with mana value equal to the number of charge counters on this artifact, counter
that spell." The card was a log line: it arrived with two counters for free and countered
nothing. Now the counter step checks it, X is what the pilot paid for, and the default
second main phase no longer casts X spells for X = 0.

Run: python tests/test_chalice_of_the_void.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from data.deck import load_deck_from_file           # noqa: E402
from engine.counter_resolver import try_counter_spell   # noqa: E402
from engine.game_state import GameState             # noqa: E402

CHALICE = "Chalice of the Void"


def _cards(path, *names):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(path)
    return [next(c for c in main if c.name == n) for n in names]


def test_chalice_on_one_counters_one_drops_only():
    (chalice,) = _cards("decks/eldrazi_tron_modern.txt", CHALICE)
    one, two = _cards("decks/boros_energy_modern.txt", "Guide of Souls", "Ajani, Nacatl Pariah")
    tron, energy = GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)
    chalice.counters = 1
    tron.zones.battlefield.append(chalice)
    with contextlib.redirect_stdout(io.StringIO()):
        assert try_counter_spell(None, tron, energy, one) is True
        assert try_counter_spell(None, tron, energy, two) is False


def test_x_is_what_was_paid():
    (chalice,) = _cards("decks/eldrazi_tron_modern.txt", CHALICE)
    gs = GameState(mainboard=[], on_play=True)
    from engine.card_handlers_verified import _chalice_of_the_void_etb
    with contextlib.redirect_stdout(io.StringIO()):
        _chalice_of_the_void_etb(gs, chalice)
    assert chalice.counters == 0, "nothing paid: X = 0"
    chalice._chalice_x = 1
    with contextlib.redirect_stdout(io.StringIO()):
        _chalice_of_the_void_etb(gs, chalice)
    assert chalice.counters == 1


if __name__ == "__main__":
    test_chalice_on_one_counters_one_drops_only()
    test_x_is_what_was_paid()
    print("ok")
