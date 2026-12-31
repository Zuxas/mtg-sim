"""A fetch land finds a colour the hand needs before it finds a basic.

Fetching took a basic land whenever one was in the library ("save life"), whatever the
colours. Goryo's Vengeance fetched Plains then Swamp with Marsh Flats and held blue cards
for eight turns with Watery Grave and Hallowed Fountain in the library.

Run: python tests/test_fetch_finds_missing_colour.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from data.deck import load_deck_from_file      # noqa: E402
from engine.game_state import GameState        # noqa: E402

DECK = "decks/goryos_vengeance_modern.txt"


def _setup(in_play, in_hand):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)

    def take(name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    gs = GameState(mainboard=[], on_play=True)
    for n in in_play:
        gs.zones.battlefield.append(take(n))
    for n in in_hand:
        gs.zones.hand.append(take(n))
    fetch = take("Marsh Flats")
    gs.zones.hand.append(fetch)
    gs.zones.library.extend(pool)
    return gs, fetch


def test_blue_card_in_hand_fetches_a_blue_land():
    gs, fetch = _setup(["Plains"], ["Psychic Frog"])            # Frog costs {U}{B}
    with contextlib.redirect_stdout(io.StringIO()):
        gs.play_land(fetch)
    found = [c for c in gs.zones.battlefield if c.is_land() and c.name != "Plains"]
    assert len(found) == 1
    assert "U" in gs._land_colors(found[0]), found[0].name      # Watery Grave or Hallowed Fountain


def test_land_colours():
    gs, _fetch = _setup([], [])
    by_name = {c.name: c for c in gs.zones.library}
    assert gs._land_colors(by_name["Watery Grave"]) == {"U", "B"}
    assert gs._land_colors(by_name["Plains"]) == {"W"}


if __name__ == "__main__":
    test_blue_card_in_hand_fetches_a_blue_land()
    test_land_colours()
    print("ok")
