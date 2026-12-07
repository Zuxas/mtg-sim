"""#139: Goryo's match APL casts Faithful Mending, its discard outlet.

Before, the APL had no code for it: the only way a reanimation target reached
the graveyard was Psychic Frog.

Run: python tests/test_goryos_faithful_mending.py
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.deck import load_deck_from_file
from engine.game_state import GameState
from apl.goryos_match import GoryosMatchAPL, ATRAXA, GORYOS, MENDING

DECK, _ = load_deck_from_file("decks/goryos_vengeance_modern.txt")
LAND = next(c.name for c in DECK if c.is_land())


def _card(name):
    return copy.copy(next(c for c in DECK if c.name == name))


FROG = "Psychic Frog"
SHRINE = "Godless Shrine"


def _setup(mana):
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp, opp._match_opp = opp, gs
    gs.turn = 3
    gs.land_played = True
    for color, n in mana.items():
        gs.mana_pool.add(color, n)
    gs.zones.hand = [_card(MENDING), _card(ATRAXA), _card(GORYOS)]
    gs.zones.library = [_card(LAND) for _ in range(10)]
    return gs, opp


def test_mending_discards_atraxa_and_goryos_reanimates_it():
    gs, opp = _setup({"W": 1, "U": 1, "B": 2})
    life = gs.life
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert any(c.name == ATRAXA for c in gs.zones.battlefield), "Atraxa not reanimated"
    assert any(c.name == MENDING for c in gs.zones.graveyard), "Mending not cast"
    assert any(c.name == GORYOS for c in gs.zones.graveyard)
    assert gs.life == life + 2, gs.life


def test_mending_waits_without_blue():
    gs, opp = _setup({"W": 1, "B": 3})
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert any(c.name == MENDING for c in gs.zones.hand), "cast without {U}"
    assert any(c.name == ATRAXA for c in gs.zones.hand)


def test_countered_mending_does_not_resolve():
    """Mending goes through gs.cast_spell, so the opponent's counter window
    applies: countered, it neither gains life nor discards."""
    import engine.counter_resolver as cr
    gs, opp = _setup({"W": 1, "U": 1, "B": 2})
    gs._match_opp_apl = object()
    life = gs.life
    real = cr.try_counter_spell
    cr.try_counter_spell = lambda *a: True
    try:
        GoryosMatchAPL().main_phase_match(gs, opp)
    finally:
        cr.try_counter_spell = real
    assert any(c.name == MENDING for c in gs.zones.graveyard)
    assert gs.spells_cast_this_turn >= 1
    assert gs.life == life, "countered Mending gained life"
    assert any(c.name == ATRAXA for c in gs.zones.hand), "countered Mending discarded"


def test_high_noon_blocks_second_spell():
    gs, opp = _setup({"W": 1, "U": 1, "B": 2})
    opp.zones.battlefield.append(copy.copy(DECK[0]))
    opp.zones.battlefield[-1].name = "High Noon"
    gs.spells_cast_this_turn = 1
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert any(c.name == MENDING for c in gs.zones.hand), "cast through High Noon"


def test_turn_two_mending_keeps_next_land_drop():
    """T2 on two lands: draw Frog + Shrine. Discard Atraxa and a Frog,
    keep Godless Shrine for the T3 Goryo's."""
    gs, opp = _setup({"W": 1, "U": 1})
    gs.turn = 2
    gs.zones.hand.append(_card(FROG))
    gs.zones.library = [_card(FROG), _card(SHRINE)] + [_card(LAND) for _ in range(8)]
    GoryosMatchAPL().main_phase_match(gs, opp)
    hand = [c.name for c in gs.zones.hand]
    assert any(c.name == ATRAXA for c in gs.zones.graveyard), hand
    assert SHRINE in hand, hand
    assert GORYOS in hand and FROG in hand, hand


def _high_noon(opp):
    opp.zones.battlefield.append(copy.copy(DECK[0]))
    opp.zones.battlefield[-1].name = "High Noon"


def test_high_noon_blocks_goryos_after_mending():
    """codex round 3: Mending is the one spell this turn, so Goryo's is
    blocked and Atraxa stays in the graveyard."""
    gs, opp = _setup({"W": 1, "U": 1, "B": 2})
    _high_noon(opp)
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert gs.spells_cast_this_turn == 1, gs.spells_cast_this_turn
    assert not any(c.name == ATRAXA for c in gs.zones.battlefield), "Goryo's through High Noon"
    assert any(c.name == GORYOS for c in gs.zones.hand)


def test_countered_goryos_does_not_reanimate():
    """codex round 3: Mending resolves, Goryo's is countered."""
    import engine.counter_resolver as cr
    gs, opp = _setup({"W": 1, "U": 1, "B": 2})
    gs._match_opp_apl = object()
    seen = []
    real = cr.try_counter_spell
    cr.try_counter_spell = lambda a, o, g, card: seen.append(card.name) or card.name == GORYOS
    try:
        GoryosMatchAPL().main_phase_match(gs, opp)
    finally:
        cr.try_counter_spell = real
    assert MENDING in seen and GORYOS in seen, seen
    assert not any(c.name == ATRAXA for c in gs.zones.battlefield), "countered Goryo's reanimated"
    assert any(c.name == GORYOS for c in gs.zones.graveyard)


def test_goryos_then_ephemerate_keeps_atraxa():
    """Atraxa in the graveyard; {1}{B}{W}: Goryo's then Ephemerate, both cast
    normally. Atraxa stays (no end-step exile), Ephemerate exiled for rebound."""
    gs, opp = _setup({"W": 1, "B": 2})
    eph = _card("Ephemerate")
    gs.zones.hand = [_card(GORYOS), eph]
    gs.zones.graveyard = [_card(ATRAXA)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    assert any(c.name == ATRAXA for c in gs.zones.battlefield)
    assert gs.spells_cast_this_turn == 2, gs.spells_cast_this_turn
    assert eph in gs.zones.exile and apl._ephemerate_rebounds == 1
    assert apl._goryo_exiles == []
    apl.own_end_step(gs, opp)
    assert any(c.name == ATRAXA for c in gs.zones.battlefield), "exiled despite Ephemerate"


def _counter_first_goryos():
    """Patch the counter hook to counter only the first Goryo's cast."""
    import engine.counter_resolver as cr
    real, hits = cr.try_counter_spell, []

    def hook(a, o, g, card):
        if card.name != GORYOS:
            return False
        hits.append(card)
        return len(hits) == 1
    cr.try_counter_spell = hook
    return lambda: setattr(cr, "try_counter_spell", real)


def test_countered_goryos_keeps_flex_mana():
    """codex round 4: four dual lands (flex), Goryo's countered. The mana
    held for Ephemerate goes back as flex, so Psychic Frog ({U}{B}) is cast."""
    gs, opp = _setup({})
    gs.mana_pool.flex = 4
    gs._match_opp_apl = object()
    gs.zones.hand = [_card(GORYOS), _card("Ephemerate"), _card(FROG)]
    gs.zones.graveyard = [_card(ATRAXA)]
    restore = _counter_first_goryos()
    try:
        GoryosMatchAPL().main_phase_match(gs, opp)
    finally:
        restore()
    assert gs.mana_pool.W == 0, gs.mana_pool
    assert any(c.name == FROG for c in gs.zones.battlefield), "Frog not cast"
    assert not any(c.name == ATRAXA for c in gs.zones.battlefield)


def test_postcombat_goryos_uses_pilot_and_exiles_at_end_step():
    """codex round 4: first Goryo's countered in main one; the second one,
    cast postcombat from a fresh view (empty resolver map, as the match
    runner builds it), still arms the end-step exile."""
    gs, opp = _setup({})
    gs.mana_pool.flex = 4
    gs._match_opp_apl = object()
    gs.zones.hand = [_card(GORYOS), _card(GORYOS)]
    gs.zones.graveyard = [_card(ATRAXA)]
    apl = GoryosMatchAPL()
    restore = _counter_first_goryos()
    try:
        apl.main_phase_match(gs, opp)
        assert not any(c.name == ATRAXA for c in gs.zones.battlefield)
        post = GameState(mainboard=[], on_play=True)
        post._match_opp, post._match_opp_apl, post.turn = opp, gs._match_opp_apl, gs.turn
        post.zones.hand, post.zones.battlefield = gs.zones.hand, gs.zones.battlefield
        post.zones.graveyard, post.zones.library = gs.zones.graveyard, gs.zones.library
        post.mana_pool = gs.mana_pool
        post.spells_cast_this_turn = gs.spells_cast_this_turn
        apl.main_phase2(post)
    finally:
        restore()
    assert any(c.name == ATRAXA for c in post.zones.battlefield), "postcombat Goryo's missed"
    apl.own_end_step(post, opp)
    assert not any(c.name == ATRAXA for c in post.zones.battlefield), "Atraxa kept forever"
    assert any(c.name == ATRAXA for c in post.zones.exile)


def _postcombat_view(gs, opp):
    """A fresh view sharing gs's zones/pool, as the match runner builds it."""
    post = GameState(mainboard=[], on_play=True)
    post._match_opp, post.turn = opp, gs.turn
    post._match_opp_apl = getattr(gs, "_match_opp_apl", None)
    post.zones.hand, post.zones.battlefield = gs.zones.hand, gs.zones.battlefield
    post.zones.graveyard, post.zones.library = gs.zones.graveyard, gs.zones.library
    post.zones.exile = gs.zones.exile
    post.mana_pool = gs.mana_pool
    post.spells_cast_this_turn = gs.spells_cast_this_turn
    return post


def test_two_goryos_both_exiled_at_end_step():
    """codex round 5: two successful Goryo's (main one + postcombat), no
    Ephemerate. Both reanimated creatures are exiled at the end step."""
    gs, opp = _setup({})
    gs.mana_pool.flex = 4
    gs.zones.hand = [_card(GORYOS), _card(GORYOS)]
    gs.zones.graveyard = [_card(ATRAXA), _card("Griselbrand")]
    gs.zones.library = [_card(LAND) for _ in range(20)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    post = _postcombat_view(gs, opp)
    apl.main_phase2(post)
    names = [c.name for c in post.zones.battlefield]
    assert ATRAXA in names and "Griselbrand" in names, names
    apl.own_end_step(post, opp)
    names = [c.name for c in post.zones.battlefield]
    assert ATRAXA not in names and "Griselbrand" not in names, names


def test_ephemerate_rescues_only_its_target():
    """Two Goryo's creatures, one Ephemerate: the blinked one stays, the
    other is still exiled."""
    gs, opp = _setup({})
    gs.mana_pool.flex = 4
    gs.zones.hand = [_card(GORYOS), _card(GORYOS)]
    gs.zones.graveyard = [_card(ATRAXA), _card("Griselbrand")]
    gs.zones.library = [_card(LAND) for _ in range(20)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    post = _postcombat_view(gs, opp)
    apl.main_phase2(post)
    post.zones.hand.append(_card("Ephemerate"))
    post.mana_pool.W = 1
    apl.main_phase2(post)
    assert len(apl._goryo_exiles) == 1, apl._goryo_exiles
    apl.own_end_step(post, opp)
    names = [c.name for c in post.zones.battlefield]
    assert names.count(ATRAXA) + names.count("Griselbrand") == 1, names


def test_postcombat_ephemerate_blinks_riddler():
    """codex round 5: Riddler on the battlefield, W available postcombat:
    Ephemerate is cast and Riddler's ETB draws a card (as at HEAD)."""
    gs, opp = _setup({"W": 1})
    gs.zones.hand = [_card("Ephemerate")]
    riddler = _card("Quantum Riddler")
    riddler.turn_entered, riddler.summoning_sickness = 1, False
    gs.zones.battlefield = [riddler]
    GoryosMatchAPL().main_phase2(gs)
    assert not any(c.name == "Ephemerate" for c in gs.zones.hand), "Ephemerate held"
    # empty hand: Riddler's static makes the ETB draw 1 into 2 (one ETB only)
    assert len(gs.zones.hand) == 2, gs.zones.hand
    # codex round 6: it really left and re-entered (sick, entered this turn)
    assert [c for c in gs.zones.battlefield if c is riddler], "Riddler gone"
    assert not [c for c in gs.zones.exile if c is riddler]
    assert riddler.turn_entered == gs.turn and riddler.summoning_sickness
    assert gs.revolt_this_turn, "no permanent-left notice"


def test_postcombat_ephemerate_atraxa_uses_registered_etb():
    """codex round 7: a value-blinked Atraxa runs the registered handler (one
    card per type from the top 10), not the legacy draw-4: ten lands -> 1 card."""
    gs, opp = _setup({"W": 1})
    gs.zones.hand = [_card("Ephemerate")]
    atraxa = _card(ATRAXA)
    atraxa.turn_entered, atraxa.summoning_sickness = 1, False
    gs.zones.battlefield = [atraxa]
    GoryosMatchAPL().main_phase2(gs)
    assert not any(c.name == "Ephemerate" for c in gs.zones.hand), "Ephemerate held"
    assert len(gs.zones.hand) == 1 and gs.zones.hand[0].is_land(), gs.zones.hand
    assert atraxa.turn_entered == gs.turn and atraxa.summoning_sickness


def test_postcombat_ephemerate_solitude_uses_registered_etb():
    """codex round 7: a value-blinked Solitude removes an opposing token via
    leave_battlefield: opp gains its power, gets the permanent-left notice,
    and the token ceases to exist (not left in exile)."""
    gs, opp = _setup({"W": 1})
    gs.zones.hand = [_card("Ephemerate")]
    sol = _card("Solitude")
    sol.turn_entered, sol.summoning_sickness = 1, False
    gs.zones.battlefield = [sol]
    tok = opp._make_token("Goblin", "1", "1", "Token Creature - Goblin")
    life = opp.life
    GoryosMatchAPL().main_phase2(gs)
    assert not any(c.name == "Ephemerate" for c in gs.zones.hand), "Ephemerate held"
    assert not [c for c in opp.zones.battlefield if c is tok], "token not removed"
    assert not [c for c in opp.zones.exile if c is tok], "token left in exile"
    assert opp.life == life + 1, opp.life
    assert opp.revolt_this_turn, "no permanent-left notice for opp"


def test_two_ephemerates_two_rebounds():
    """codex round 6: Goryo's + two Ephemerates, Atraxa in the graveyard.
    Main one rescues Atraxa, postcombat value-blinks it: two rebounds, so the
    next main phase blinks Atraxa twice (8 cards)."""
    gs, opp = _setup({})
    gs.mana_pool.flex = 4
    gs.zones.hand = [_card(GORYOS), _card("Ephemerate"), _card("Ephemerate")]
    gs.zones.graveyard = [_card(ATRAXA)]
    gs.zones.library = [_card(LAND) for _ in range(30)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    post = _postcombat_view(gs, opp)
    apl.main_phase2(post)
    assert not any(c.name == "Ephemerate" for c in post.zones.hand)
    assert apl._ephemerate_rebounds == 2, apl._ephemerate_rebounds
    apl.own_end_step(post, opp)
    nxt = _postcombat_view(post, opp)
    nxt.turn += 1
    nxt.mana_pool.flex = 0
    before = len(nxt.zones.library)
    apl.main_phase_match(nxt, opp)
    assert before - len(nxt.zones.library) == 8, before - len(nxt.zones.library)
    assert apl._ephemerate_rebounds == 0


def test_atraxa_draws_ephemerate_and_it_is_cast():
    """codex round 5: one Goryo's, Atraxa in the graveyard, Ephemerate on
    top of the library. Atraxa's ETB draws it; with W left it saves Atraxa."""
    gs, opp = _setup({"W": 1, "B": 2})
    gs.zones.hand = [_card(GORYOS)]
    gs.zones.graveyard = [_card(ATRAXA)]
    gs.zones.library = [_card("Ephemerate")] + [_card(LAND) for _ in range(10)]
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    assert not any(c.name == "Ephemerate" for c in gs.zones.hand), "drawn Ephemerate held"
    apl.own_end_step(gs, opp)
    assert any(c.name == ATRAXA for c in gs.zones.battlefield), "Atraxa exiled"


if __name__ == "__main__":
    test_two_goryos_both_exiled_at_end_step()
    test_ephemerate_rescues_only_its_target()
    test_postcombat_ephemerate_blinks_riddler()
    test_postcombat_ephemerate_atraxa_uses_registered_etb()
    test_postcombat_ephemerate_solitude_uses_registered_etb()
    test_two_ephemerates_two_rebounds()
    test_atraxa_draws_ephemerate_and_it_is_cast()
    test_countered_goryos_keeps_flex_mana()
    test_postcombat_goryos_uses_pilot_and_exiles_at_end_step()
    test_high_noon_blocks_goryos_after_mending()
    test_countered_goryos_does_not_reanimate()
    test_goryos_then_ephemerate_keeps_atraxa()
    test_mending_discards_atraxa_and_goryos_reanimates_it()
    test_mending_waits_without_blue()
    test_countered_mending_does_not_resolve()
    test_high_noon_blocks_second_spell()
    test_turn_two_mending_keeps_next_land_drop()
    print("test_goryos_faithful_mending: OK")
