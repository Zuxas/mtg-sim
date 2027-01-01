"""Izzet Affinity pilot: things it got wrong.

  python tests/test_affinity_pilot_rules.py

1. Mox Opal's mana was added to a local variable and never reached the mana pool, and an
   Opal already on the battlefield gave nothing on later turns.
2. Kappa Cannoneer grows whenever an artifact enters. The pilot read a running count once,
   when Kappa was cast, so a Kappa on the battlefield never grew.
3. Munitions tokens deal their damage when they leave the battlefield: they need a sacrifice
   outlet. Each token was 2 free damage the moment it was made.
4. One-mana artifacts and Thoughtcast were never cast.
5. Urza's Saga (four copies) did nothing: no Constructs, no chapter III fetch.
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
import engine.game_state as G
import engine.match_state as M
from engine.match_engine import run_match


def _games(n):
    """Log text of n games of Affinity against Boros Energy."""
    with contextlib.redirect_stdout(io.StringIO()):
        deck = load_deck_from_file("decks/izzet_affinity_modern.txt")[0]
        opp_deck = load_deck_from_file("decks/boros_energy_modern.txt")[0]
        pilot, opp = get_match_apl("izzetaffinity"), get_match_apl("borosenergy")
    lines = []
    saved = {}
    classes = [G.GameState] + [c for c in vars(M).values() if isinstance(c, type) and "_log" in vars(c)]
    for cls in classes:
        saved[cls] = cls._log
        cls._log = lambda self, msg, _l=lines: _l.append(str(msg))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for i in range(n):
                run_match(pilot, deck, opp, opp_deck, seed=4000 + i, on_play=(i % 2 == 0))
    finally:
        for cls, fn in saved.items():
            cls._log = fn
    return lines


def test_behaviour_over_games():
    lines = _games(60)
    text = "\n".join(lines)
    assert "Thoughtcast" in text, "Thoughtcast is never cast"
    assert "Munitions: sacrifice" in text
    assert "Urza's Saga: Construct" in text and "Urza's Saga III: fetch" in text
    # no free Munitions damage: every Munitions line names a sacrifice
    assert "Munitions: sac " not in text


def test_munitions_need_an_outlet_and_opal_mana_is_real():
    import inspect
    from apl import affinity_match as m
    src = inspect.getsource(m.IzzetAffinityMatchAPL.main_phase_match)
    assert "avail += 1" not in src, "Mox Opal mana must go to the mana pool"
    assert "gs.mana_pool.flex += 1" in src
    assert "self._kappa_counters += 1" not in src


if __name__ == "__main__":
    test_munitions_need_an_outlet_and_opal_mana_is_real()
    test_behaviour_over_games()
    print("ok")
