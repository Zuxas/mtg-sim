"""A card with a land on its back can be played as that land (Witch Enchanter //
Witch-Blessed Meadow): it uses the land drop, enters tapped, and taps for mana later."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.deck import load_deck_from_text
from engine.game_state import GameState


def main():
    deck, _ = load_deck_from_text("1 Witch Enchanter\n1 Plains\n20 Island")
    witch = next(c for c in deck if c.name == "Witch Enchanter")
    plains = next(c for c in deck if c.name == "Plains")
    assert GameState.has_land_face(witch) and not GameState.has_land_face(plains)

    gs = GameState(deck)
    gs.zones.hand[:] = [witch]
    gs.zones.library[:] = [c for c in deck if c is not witch]
    assert gs.play_land_face(witch)
    assert witch in gs.zones.battlefield and witch not in gs.zones.hand
    assert witch.is_land() and witch.name == "Witch-Blessed Meadow" and witch.tapped
    assert not gs.can_play_land(), "it used the land drop"

    witch.tapped = False                       # next turn
    gs.tap_lands()
    assert gs.mana_pool.can_pay("{W}", 1), "the Meadow taps for white"
    print("ok")


if __name__ == "__main__":
    main()
