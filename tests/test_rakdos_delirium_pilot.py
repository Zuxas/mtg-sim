"""Rakdos Delirium pilot: the sizes that follow the graveyard.

1. Nethergoyf's power is the number of card types in the graveyard, toughness one more.
2. Moonshadow arrives as a 1/1 (a 7/7 with six -1/-1 counters) and grows by one for each
   permanent card that reaches the graveyard.
3. Dark Matter Manipulator gets +2/+0 for every seven cards in the graveyard.

Run: python tests/test_rakdos_delirium_pilot.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import rakdos_delirium_match as m          # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402
from engine.match_state import safe_power, safe_toughness   # noqa: E402

DECK = "decks/rakdos_delirium_postban_modern.txt"


def _setup():
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)

    def take(name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    return GameState(mainboard=[], on_play=True), take


def test_nethergoyf_counts_card_types():
    gs, take = _setup()
    goyf = take(m.GOYF)
    gs.zones.battlefield.append(goyf)
    pilot = m.RakdosDeliriumMatchAPL()
    pilot._refresh(gs)
    assert (safe_power(goyf), safe_toughness(goyf)) == (0, 1)
    gs.zones.graveyard.extend([take(m.BOLT), take(m.BAUBLE), take("Swamp")])   # instant, artifact, land
    pilot._refresh(gs)
    assert (safe_power(goyf), safe_toughness(goyf)) == (3, 4)
    gs.zones.graveyard.append(take(m.FOMO))        # enchantment creature: two more types
    pilot._refresh(gs)
    assert safe_power(goyf) == 5 and pilot._delirium(gs)


def test_moonshadow_sheds_counters():
    gs, take = _setup()
    moon = take(m.MOONSHADOW)
    gs.zones.battlefield.append(moon)
    pilot = m.RakdosDeliriumMatchAPL()
    pilot._refresh(gs)
    assert safe_power(moon) == 1, safe_power(moon)
    gs.zones.graveyard.extend([take(m.BAUBLE), take("Swamp"), take(m.BOLT)])   # two permanents, one instant
    pilot._refresh(gs)
    assert safe_power(moon) == 3, safe_power(moon)


def test_manipulator_grows_per_seven_cards():
    gs, take = _setup()
    man = take(m.MANIPULATOR)
    gs.zones.battlefield.append(man)
    pilot = m.RakdosDeliriumMatchAPL()
    for name in (m.BOLT, m.BOLT, m.BAUBLE, m.BAUBLE, "Swamp", m.WRAITH, m.WRAITH):
        gs.zones.graveyard.append(take(name))
    pilot._refresh(gs)
    assert safe_power(man) == 3


if __name__ == "__main__":
    test_nethergoyf_counts_card_types()
    test_moonshadow_sheds_counters()
    test_manipulator_grows_per_seven_cards()
    print("ok")
