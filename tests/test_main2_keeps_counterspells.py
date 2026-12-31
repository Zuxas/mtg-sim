"""The second main phase must not throw cards away.

The default second main phase cast everything castable, lowest cost first. For a match
pilot that meant a counterspell cast on its own turn with nothing to counter, and for
Goryo's Vengeance an Ephemerate with no creature to blink. Counterspells are now never
cast there, and the Goryo's pilot casts nothing there.

Run: python tests/test_main2_keeps_counterspells.py
"""
import contextlib
import io
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import get_match_apl                      # noqa: E402
from data.deck import load_deck_from_file          # noqa: E402
from engine.match_engine import run_match          # noqa: E402
from engine.stack import classify_card, InteractionType   # noqa: E402
import engine.game_state as G                      # noqa: E402

GAMES = 40


def casts_from_main2(key_a, deck_a, key_b, deck_b):
    """(card name, is counterspell) for every cast_spell call made inside main_phase2."""
    seen = []
    orig = G.GameState.cast_spell

    def spy(self, card, *a, **k):
        if any(f.name == "main_phase2" for f in traceback.extract_stack()):
            seen.append((card.name, classify_card(card) == InteractionType.COUNTER))
        return orig(self, card, *a, **k)

    G.GameState.cast_spell = spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            da, pa = load_deck_from_file(deck_a)[0], get_match_apl(key_a)
            db, pb = load_deck_from_file(deck_b)[0], get_match_apl(key_b)
            for i in range(GAMES):
                run_match(pa, da, pb, db, seed=9100 + i, on_play=(i % 2 == 0))
    finally:
        G.GameState.cast_spell = orig
    return seen


def main():
    # UW Control has no second-main override: it uses the MatchAPL default.
    seen = casts_from_main2("uwcontrol", "decks/uw_control_modern.txt",
                            "borosenergy", "decks/boros_energy_modern.txt")
    counters = sorted({n for n, is_counter in seen if is_counter})
    assert not counters, "counterspells cast in the second main phase: %s" % counters

    seen = casts_from_main2("goryos", "decks/goryos_vengeance_modern.txt",
                            "izzetprowess", "decks/izzet_prowess_modern.txt")
    mine = sorted({n for n, _ in seen if n in ("Ephemerate", "Spell Snare", "Force of Negation",
                                               "Goryo's Vengeance", "Pest Control")})
    assert not mine, "Goryo's pilot cast in the second main phase: %s" % mine
    print("ok")


if __name__ == "__main__":
    main()
