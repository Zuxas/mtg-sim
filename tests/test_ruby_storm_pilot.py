"""Ruby Storm match pilot.

1. With no way to win in reach it keeps its rituals. The pilot it replaces cast every
   ritual every turn and won 0 games in 200 against Boros Energy.
2. With a reducer in play and Wish in hand it chains the rituals and fires Grapeshot for
   the storm count: damage = spells cast before Grapeshot + 1, added to gs.damage_dealt.
3. The second main phase casts nothing (the inherited default would cast the rituals).

Run: python tests/test_ruby_storm_pilot.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import ruby_storm_match as m               # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/ruby_storm_modern.txt"


def _take(pool, name, n=1):
    out = [c for c in pool if c.name == name][:n]
    assert len(out) == n, name
    for c in out:
        pool.remove(c)
    return out


def _game(hand, battlefield, lands=3):
    with contextlib.redirect_stdout(io.StringIO()):
        pool, _sb = load_deck_from_file(DECK)
    pool = list(pool)
    me, opp = GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)
    me.turn = 3
    for name, n in hand:
        me.zones.hand.extend(_take(pool, name, n))
    for name, n in battlefield:
        me.zones.battlefield.extend(_take(pool, name, n))
    for land in _take(pool, "Mountain", lands):
        land.tapped = False
        me.zones.battlefield.append(land)
    return me, opp


def _names(cards):
    return sorted(c.name for c in cards)


def test_rituals_are_kept_without_a_way_to_win():
    me, opp = _game([(m.DESPERATE_RITUAL, 2), (m.PYRETIC_RITUAL, 1)], [])
    with contextlib.redirect_stdout(io.StringIO()):
        m.RubyStormMatchAPL().main_phase_match(me, opp)
    assert _names(me.zones.hand) == [m.DESPERATE_RITUAL, m.DESPERATE_RITUAL, m.PYRETIC_RITUAL]
    assert me.damage_dealt == 0


def test_chain_ends_in_grapeshot_for_the_storm_count():
    me, opp = _game([(m.DESPERATE_RITUAL, 2), (m.WISH, 1)], [(m.RUBY_MEDALLION, 1)])
    opp.life = 4
    with contextlib.redirect_stdout(io.StringIO()):
        m.RubyStormMatchAPL().main_phase_match(me, opp)
    # two rituals, Wish, Grapeshot: three spells before Grapeshot, so 4 damage
    assert me.damage_dealt == 4, me.damage_dealt
    assert not me.zones.hand


def test_second_main_phase_casts_nothing():
    me, _opp = _game([(m.DESPERATE_RITUAL, 2)], [])
    with contextlib.redirect_stdout(io.StringIO()):
        me.tap_lands()
        m.RubyStormMatchAPL().main_phase2(me)
    assert len(me.zones.hand) == 2


if __name__ == "__main__":
    test_rituals_are_kept_without_a_way_to_win()
    test_chain_ends_in_grapeshot_for_the_storm_count()
    test_second_main_phase_casts_nothing()
    print("ok")
