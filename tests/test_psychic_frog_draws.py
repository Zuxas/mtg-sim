"""Psychic Frog draws a card when it deals combat damage to a player.

Oracle: "Whenever this creature deals combat damage to a player or planeswalker, draw a
card." The engine handler only wrote a log line, so the Frog was a plain 1/2 in every
deck except Domain Zoo, whose pilot drew by hand (blocked or not).

Run: python tests/test_psychic_frog_draws.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl.match_apl import MatchAPL                  # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.match_engine import run_match           # noqa: E402
import engine.game_state as G                       # noqa: E402

DECK = "decks/dimir_midrange_postban_modern.txt"
FROG = "Psychic Frog"


class _Frogs(MatchAPL):
    """Casts Psychic Frog and attacks with it; nothing else."""
    def keep(self, hand, mulligans, on_play): return True
    def bottom(self, hand, n): return hand[:n]
    def main_phase(self, gs): self.main_phase_match(gs, None)

    def main_phase_match(self, gs, opponent):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if lands and not gs.land_played:
            gs.play_land(lands[0])
        gs.tap_lands()
        for c in list(gs.zones.hand):
            if c.name == FROG and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)

    def main_phase2(self, gs): pass


class _Passive(MatchAPL):
    def keep(self, hand, mulligans, on_play): return True
    def bottom(self, hand, n): return hand[:n]
    def main_phase(self, gs): pass
    def main_phase_match(self, gs, opponent): pass
    def main_phase2(self, gs): pass
    def declare_attackers(self, gs, opponent): return []
    def declare_blockers(self, gs, opponent, attackers): return {}


def test_frog_that_connects_draws():
    with contextlib.redirect_stdout(io.StringIO()):
        deck, _sb = load_deck_from_file(DECK)
    lines = []
    orig = G.GameState._log
    G.GameState._log = lambda self, msg, _l=lines: _l.append(str(msg))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for i in range(6):
                run_match(_Frogs(), deck, _Passive(), deck, seed=300 + i, on_play=True)
    finally:
        G.GameState._log = orig
    assert any("Psychic Frog: combat damage, draw" in x for x in lines), \
        "an unblocked Psychic Frog should draw a card"


if __name__ == "__main__":
    test_frog_that_connects_draws()
    print("ok")
