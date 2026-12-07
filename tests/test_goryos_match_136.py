"""#136: Goryo's match pilot against a passive opponent.

1. A Psychic Frog already in play discards a fatty on a later turn (it used
   to discard only on the turn the Frog was cast), then Goryo's fires.
2. Main phase 2 does not throw Goryo's Vengeance at an empty graveyard
   (the inherited default cast everything castable).
3. The goldfish pilot's main phase 2 no longer adds combat damage that
   gs.run_combat() already dealt.
4. A ready Goryo's (target already in the graveyard) is cast before a new
   Frog; with no target, Frog -> discard -> Goryo's still happens.
5. Main phase 2 still casts Faithful Mending and Prismatic Ending, but
   never Goryo's or Ephemerate blind.
6. The goldfish warps Quantum Riddler through the engine: {1}{U} paid in
   colors, exiled at end step, recast from exile on a later turn.

Run: python tests/test_goryos_match_136.py
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.deck import load_deck_from_file
from engine.game_state import GameState
from apl.goryos_match import (GoryosMatchAPL, ATRAXA, GORYOS, PSYCHIC,
                              EPHEMERATE, MENDING, QUANTUM)
from apl.goryo_vengeance import GoryoVengeanceAPL

DECK, _ = load_deck_from_file(os.path.join(ROOT, "decks", "goryos_vengeance_modern.txt"))
LAND = next(c.name for c in DECK if c.is_land())


def _card(name):
    return copy.copy(next(c for c in DECK if c.name == name))


def _pair(turn, mana):
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp, opp._match_opp = opp, gs
    gs.turn, gs.land_played = turn, True
    gs.mana_pool.add("B", mana)
    gs.zones.library = [_card(LAND) for _ in range(20)]
    return gs, opp


def test_frog_in_play_discards_then_goryos_fires():
    gs, opp = _pair(turn=5, mana=2)
    frog = _card(PSYCHIC)
    frog.summoning_sickness = False
    gs.zones.battlefield = [frog]
    gs.zones.hand = [_card(ATRAXA), _card(GORYOS)]
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert any(c.name == ATRAXA for c in gs.zones.battlefield), \
        [c.name for c in gs.zones.battlefield]
    assert frog.counters == 1, frog.counters


def test_main_phase2_keeps_goryos_without_a_target():
    gs, _opp = _pair(turn=3, mana=2)
    gs.zones.hand = [_card(GORYOS)]
    GoryosMatchAPL().main_phase2(gs)
    assert [c.name for c in gs.zones.hand] == [GORYOS], [c.name for c in gs.zones.hand]


def test_goldfish_main_phase2_deals_no_damage():
    gs, _opp = _pair(turn=4, mana=0)
    atraxa = _card(ATRAXA)
    atraxa.summoning_sickness = False
    gs.zones.battlefield = [atraxa]
    gs.zones.hand = []
    before = gs.damage_dealt
    GoryoVengeanceAPL().main_phase2(gs)
    assert gs.damage_dealt == before, (before, gs.damage_dealt)


def test_goldfish_frog_discard_grows_the_frog_card():
    """run_combat reads card.counters, not the pilot's own tally."""
    gs, _opp = _pair(turn=3, mana=0)
    frog = _card(PSYCHIC)
    gs.zones.battlefield = [frog]
    gs.zones.hand = [_card(ATRAXA)]
    apl = GoryoVengeanceAPL()
    apl.reset_game()
    apl._frog_up = True
    apl._try_discard_fatty_to_frog(gs)
    assert frog.counters == 1, frog.counters


def _names(zone):
    return [c.name for c in zone]


def test_ready_combo_beats_a_new_frog():
    """Atraxa already in the graveyard, {U}{B}{W}: Goryo's + Ephemerate, not Frog."""
    gs, opp = _pair(turn=4, mana=0)
    for color in "UBW":
        gs.mana_pool.add(color, 1)
    gs.zones.graveyard = [_card(ATRAXA)]
    gs.zones.hand = [_card(PSYCHIC), _card(GORYOS), _card(EPHEMERATE)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    assert ATRAXA in _names(gs.zones.battlefield), _names(gs.zones.battlefield)
    assert apl._goryo_exile is None          # Ephemerate kept it
    assert PSYCHIC in _names(gs.zones.hand), _names(gs.zones.hand)


def test_frog_supplies_the_target_then_goryos():
    """Empty graveyard, Atraxa in hand, {U}{B}{B}{B}: Frog, discard, Goryo's."""
    gs, opp = _pair(turn=4, mana=3)
    gs.mana_pool.add("U", 1)
    gs.zones.hand = [_card(PSYCHIC), _card(ATRAXA), _card(GORYOS)]
    GoryosMatchAPL().main_phase_match(gs, opp)
    bf = _names(gs.zones.battlefield)
    assert PSYCHIC in bf and ATRAXA in bf, bf


def test_main_phase2_casts_faithful_mending():
    gs, _opp = _pair(turn=3, mana=0)
    gs.mana_pool.add("W", 1)
    gs.mana_pool.add("U", 1)
    gs.zones.hand = [_card(MENDING)]
    GoryosMatchAPL().main_phase2(gs)
    assert gs.life == 22, gs.life
    assert MENDING in _names(gs.zones.graveyard), _names(gs.zones.graveyard)


def test_main_phase2_casts_prismatic_ending_on_opp_frog():
    """Post-combat interaction survives the override (codex round 2)."""
    gs, opp = _pair(turn=5, mana=0)
    gs.mana_pool.add("W", 1)
    gs.mana_pool.add("U", 1)
    gs.zones.hand = [_card("Prismatic Ending")]
    opp.zones.battlefield = [_card(PSYCHIC)]
    GoryosMatchAPL().main_phase2(gs)
    assert PSYCHIC not in _names(opp.zones.battlefield), _names(opp.zones.battlefield)
    assert _names(gs.zones.hand) == [], _names(gs.zones.hand)


def test_main_phase2_holds_goryos_and_ephemerate():
    """The fallback cast-all must not fire the combo pieces blind."""
    gs, _opp = _pair(turn=4, mana=0)
    gs.mana_pool.add("W", 3)
    gs.mana_pool.add("B", 3)
    gs.zones.hand = [_card(GORYOS), _card(EPHEMERATE)]
    GoryosMatchAPL().main_phase2(gs)
    assert sorted(_names(gs.zones.hand)) == sorted([GORYOS, EPHEMERATE]), _names(gs.zones.hand)


def _goldfish(turn):
    gs, _opp = _pair(turn=turn, mana=0)
    apl = GoryoVengeanceAPL()
    apl.reset_game()
    return gs, apl


def test_goldfish_warp_needs_blue():
    gs, apl = _goldfish(turn=3)
    gs.mana_pool.add("B", 2)
    gs.zones.hand = [_card(QUANTUM)]
    apl.main_phase(gs)
    assert _names(gs.zones.hand) == [QUANTUM], _names(gs.zones.hand)
    assert gs.mana_pool.total() == 2


def test_goldfish_warp_exiles_at_end_step_then_recasts():
    gs, apl = _goldfish(turn=3)
    gs.mana_pool.add("U", 1)
    gs.mana_pool.add("B", 1)
    gs.zones.hand = [_card(QUANTUM)]
    apl.main_phase(gs)
    assert QUANTUM in _names(gs.zones.battlefield), _names(gs.zones.battlefield)
    assert len(gs.zones.hand) == 1            # the ETB draw
    assert gs.mana_pool.total() == 0          # {1}{U} paid
    gs._end()
    riddler = next(c for c in gs.zones.exile if c.name == QUANTUM)
    assert QUANTUM not in _names(gs.zones.battlefield)
    # Later turn, five mana with {U}{U}: cast it from exile for full cost.
    gs.turn += 1
    gs.mana_pool.add("U", 2)
    gs.mana_pool.add("B", 3)
    gs.zones.hand = []
    apl.main_phase(gs)
    assert riddler in gs.zones.battlefield, _names(gs.zones.battlefield)
    assert riddler not in gs.zones.exile
    assert gs.mana_pool.total() == 0


if __name__ == "__main__":
    test_ready_combo_beats_a_new_frog()
    test_frog_supplies_the_target_then_goryos()
    test_main_phase2_casts_faithful_mending()
    test_main_phase2_casts_prismatic_ending_on_opp_frog()
    test_main_phase2_holds_goryos_and_ephemerate()
    test_goldfish_warp_needs_blue()
    test_goldfish_warp_exiles_at_end_step_then_recasts()
    test_goldfish_frog_discard_grows_the_frog_card()
    test_frog_in_play_discards_then_goryos_fires()
    test_main_phase2_keeps_goryos_without_a_target()
    test_goldfish_main_phase2_deals_no_damage()
    print("test_goryos_match_136: OK")
