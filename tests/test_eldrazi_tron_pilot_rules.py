"""Eldrazi Tron pilot: things it got wrong, and the post-ban list.

  python tests/test_eldrazi_tron_pilot_rules.py

1. Expedition Map searches for a land. The pilot drew a random card and logged it as a Tron
   piece, so Tron was rarely assembled.
2. It blocks through the MatchAPL default (it blocked one attacker with one power-4 creature).
3. The post-ban list's cards are known: Mind Stone (mana), Glaring Fleshraker (a Spawn and a
   damage per colorless spell), Warping Wail, All Is Dust, Emrakul, the Promised End.
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import APL_REGISTRY, get_match_apl
from apl import eldrazi_tron_match as m
from apl.match_apl import MatchAPL
from data.deck import load_deck_from_file
import engine.game_state as G
import engine.match_state as M
from engine.match_engine import run_match

DECK = "decks/eldrazi_tron_postban_modern.txt"


def _log_of_games(n):
    with contextlib.redirect_stdout(io.StringIO()):
        deck = load_deck_from_file(DECK)[0]
        opp_deck = load_deck_from_file("decks/boros_energy_postban_modern.txt")[0]
        pilot, opp = get_match_apl("eldrazitronpostban"), get_match_apl("borosenergypostban")
    lines, saved = [], {}
    for cls in [G.GameState] + [c for c in vars(M).values() if isinstance(c, type) and "_log" in vars(c)]:
        saved[cls] = cls._log
        cls._log = lambda self, msg, _l=lines: _l.append(str(msg))
    wins = 0
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for i in range(n):
                wins += run_match(pilot, deck, opp, opp_deck, seed=2000 + i, on_play=(i % 2 == 0)).winner == "a"
    finally:
        for cls, fn in saved.items():
            cls._log = fn
    return "\n".join(lines), wins


def test_registry_and_list():
    assert APL_REGISTRY["eldrazitronpostban"][2] == DECK
    with contextlib.redirect_stdout(io.StringIO()):
        main = load_deck_from_file(DECK)[0]
    assert len(main) == 60
    import inspect
    src = inspect.getsource(m)
    unnamed = sorted({c.name for c in main if not c.is_land() and c.name not in src})
    assert not unnamed, "cards the pilot never names: %s" % unnamed


def test_blocks_are_the_default():
    assert m.EldraziTronMatchAPL.declare_blockers is MatchAPL.declare_blockers


def test_map_finds_a_tron_piece():
    class _Card:
        def __init__(self, name, land=True):
            self.name, self._land = name, land

        def is_land(self):
            return self._land

    import inspect
    src = inspect.getsource(m.EldraziTronMatchAPL.main_phase_match)
    assert "gs.zones.draw(1)\n                    gs._log(f\"  Expedition Map" not in src
    assert "x.name in TRON_PIECES and x.name not in on_board | in_hand" in src


def test_it_plays_the_new_cards_and_wins_games():
    text, wins = _log_of_games(80)
    assert "Glaring Fleshraker:" in text
    assert "Warping Wail: exile" in text
    assert wins >= 16, "%d of 80" % wins


if __name__ == "__main__":
    test_registry_and_list()
    test_blocks_are_the_default()
    test_map_finds_a_tron_piece()
    test_it_plays_the_new_cards_and_wins_games()
    print("ok")
