"""Hand-resolved removal in the Modern pilots goes through the engine's rules (#198).

engine.effect_primitives.can_target / survives / remove_permanent: hexproof,
shroud, ward and indestructible are honoured, tokens vanish, revolt is told.
Cards are built by data.deck._build_cards, the loader's own path, so the
keyword tags are the ones a real deck gets.

Run: python tests/test_removal_rules_198.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Tag
from data.deck import _build_cards
from engine.game_state import GameState
from engine.zones import Zones
from engine.effect_primitives import (can_target, survives, remove_permanent,
                                      destroy_all_creatures, damage_any,
                                      damage_creature, destroy, exile,
                                      bounce_to_hand)

ORACLE = {
    "Sylvan Caryatid": ("Creature — Plant", "0", "3",
                        "Defender, hexproof\n{T}: Add one mana of any color."),
    "Darksteel Myr": ("Artifact Creature — Myr", "0", "1",
                      "Indestructible\n{T}: Add {C}."),
    "Adeline's Ward Bear": ("Creature — Bear", "2", "2", "Ward {2}"),
    "Grizzly Bears": ("Creature — Bear", "2", "2", ""),
    "Goblin Token": ("Token Creature — Goblin", "1", "1", ""),
    "Pro-Red Knight": ("Creature — Knight", "3", "2", "Protection from red"),
    "Pro-Black Knight": ("Creature — Knight", "3", "2", "Protection from black"),
}


def _cards(*names):
    data = {n: {"type_line": t, "power": p, "toughness": tg, "oracle_text": o,
                "mana_cost": "{1}", "cmc": 1}
            for n, (t, p, tg, o) in ORACLE.items()}
    return [_build_cards([(1, n)], data)[0] for n in names]


def _gs(*cards):
    gs = GameState.__new__(GameState)
    gs.zones = Zones([])
    gs.zones.battlefield.extend(cards)
    gs.revolt_this_turn = False
    gs.life, gs.damage_dealt = 20, 0
    gs._log = lambda *_: None
    return gs


def test_loader_tags_the_keywords_the_gate_reads():
    caryatid, myr, ward = _cards("Sylvan Caryatid", "Darksteel Myr", "Adeline's Ward Bear")
    assert "hexproof" in caryatid.tags
    assert "indestructible" in myr.tags
    assert "ward" in ward.tags


def test_targeting_skips_hexproof_and_ward():
    caryatid, ward, bear = _cards("Sylvan Caryatid", "Adeline's Ward Bear", "Grizzly Bears")
    assert not can_target(caryatid)
    assert not can_target(ward)
    assert can_target(bear)


def test_indestructible_survives_destroy_and_damage_not_exile_or_shrink():
    (myr,) = _cards("Darksteel Myr")
    assert survives(myr, "destroy") and survives(myr, "damage", 3)
    assert not survives(myr, "exile") and not survives(myr, "shrink", 5)
    opp = _gs(myr)
    assert not remove_permanent(opp, myr, "damage", 3)
    assert myr in opp.zones.battlefield and not opp.revolt_this_turn
    assert remove_permanent(opp, myr, "exile")
    assert opp.zones.exile == [myr] and opp.revolt_this_turn


def test_damage_below_toughness_does_nothing():
    (bear,) = _cards("Grizzly Bears")
    opp = _gs(bear)
    assert not remove_permanent(opp, bear, "damage", 1)
    assert remove_permanent(opp, bear, "damage", 2)
    assert opp.zones.graveyard == [bear]


def test_removed_token_goes_nowhere_but_revolt_counts():
    (tok,) = _cards("Goblin Token")
    opp = _gs(tok)
    assert remove_permanent(opp, tok)
    assert opp.zones.graveyard == [] and opp.zones.exile == []
    assert opp.revolt_this_turn


def test_wrath_primitive_spares_indestructible():
    myr, bear = _cards("Darksteel Myr", "Grizzly Bears")
    me, opp = _gs(), _gs(myr, bear)
    me._match_opp = opp
    destroy_all_creatures(me, {})
    assert opp.zones.battlefield == [myr] and opp.zones.graveyard == [bear]


def test_damage_any_hits_a_creature_it_kills_not_the_biggest():
    caryatid, bear = _cards("Sylvan Caryatid", "Grizzly Bears")
    caryatid.power = "5"                      # biggest, but hexproof
    me, opp = _gs(), _gs(caryatid, bear)
    me._match_opp = opp
    damage_any(me, {}, n=2)
    assert opp.zones.battlefield == [caryatid] and opp.zones.graveyard == [bear]


def test_explicit_target_must_be_legal():
    """A chosen_target the spell can't target fizzles; it does not fall back."""
    for prim, kw in ((damage_creature, {"n": 3, "target": "target"}),
                     (destroy, {}), (exile, {})):
        caryatid, bear = _cards("Sylvan Caryatid", "Grizzly Bears")
        me, opp = _gs(), _gs(caryatid, bear)
        me._match_opp = opp
        prim(me, {"chosen_target": caryatid}, **kw)
        assert opp.zones.battlefield == [caryatid, bear], prim.__name__


def test_any_target_burn_and_bounce_honor_explicit_target():
    """damage_any / bounce_to_hand: an illegal or departed chosen_target fizzles
    (no other creature, no face); a legal one is hit even if not the biggest."""
    for prim, kw in ((damage_any, {"n": 3}), (bounce_to_hand, {})):
        caryatid, bear, big = _cards("Sylvan Caryatid", "Grizzly Bears", "Grizzly Bears")
        big.power = "3"
        gone = _cards("Grizzly Bears")[0]          # not on the battlefield
        for chosen in (caryatid, gone):
            me, opp = _gs(), _gs(caryatid, bear, big)
            opp.life = 20
            me._match_opp = opp
            prim(me, {"chosen_target": chosen}, **kw)
            assert opp.zones.battlefield == [caryatid, bear, big], prim.__name__
            assert opp.life == 20 and me.damage_dealt == 0, prim.__name__
        me, opp = _gs(), _gs(caryatid, bear, big)
        me._match_opp = opp
        prim(me, {"chosen_target": bear}, **kw)
        assert opp.zones.battlefield == [caryatid, big], prim.__name__


# --- pilots on real GameStates, real cards from the loader -------------------

def _real(*names):
    from data.deck import load_deck_from_text
    main, _ = load_deck_from_text("\n".join(f"1 {n}" for n in names))
    pool, out = list(main), []
    for n in names:                    # distinct objects for repeated names
        c = next(c for c in pool if c.name == n)
        pool.remove(c); out.append(c)
    return out


def _match(lands, hand, opp_board, turn=4):
    me, opp = GameState([], on_play=True), GameState([], on_play=False)
    me._match_opp, opp._match_opp = opp, me
    me.turn = opp.turn = turn
    me.zones.battlefield = list(lands)
    me.zones.hand = list(hand)
    me.zones.library = _real(*["Island"] * 10)
    opp.zones.battlefield = list(opp_board)
    return me, opp


def test_jeskai_blink_bolt_skips_hexproof_indestructible_and_protection():
    from apl.jeskai_blink_match import JeskaiBlinkMatchAPL
    caryatid, myr, knight, bear = _cards("Sylvan Caryatid", "Darksteel Myr",
                                         "Pro-Red Knight", "Grizzly Bears")
    caryatid.power = myr.power = "5"          # bigger than the bear, but illegal
    me, opp = _match(_real("Mountain"), _real("Lightning Bolt"),
                     [caryatid, myr, knight, bear], turn=3)
    JeskaiBlinkMatchAPL().main_phase_match(me, opp)
    assert opp.zones.graveyard == [bear], opp.zones.graveyard
    assert {caryatid, myr, knight} <= set(opp.zones.battlefield)


def test_jeskai_blink_discharge_not_cast_without_a_legal_target():
    from apl.jeskai_blink_match import JeskaiBlinkMatchAPL
    (caryatid,) = _cards("Sylvan Caryatid")
    (gd,) = _real("Galvanic Discharge")
    me, opp = _match(_real("Mountain"), [gd], [caryatid], turn=3)
    JeskaiBlinkMatchAPL().main_phase_match(me, opp)
    assert gd in me.zones.hand and getattr(me, "energy", 0) == 0
    assert me.damage_dealt == 0 and opp.life == 20
    assert caryatid in opp.zones.battlefield


def _control(hand, opp_board):
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    lands = _real("Plains", "Plains", "Island", "Mountain")
    me, opp = _match(lands, _real(*hand), opp_board)
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    return me, opp


def test_jeskai_control_verdict_spares_indestructible_and_hits_both_sides():
    myr, bear = _cards("Darksteel Myr", "Grizzly Bears")
    (mine,) = _cards("Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    lands = _real("Plains", "Plains", "Island", "Mountain")
    me, opp = _match(lands + [mine], _real("Supreme Verdict"), [myr, bear])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert myr in opp.zones.battlefield and bear in opp.zones.graveyard
    assert mine in me.zones.graveyard                 # Verdict is two-sided


def test_jeskai_control_flame_and_ending_skip_hexproof():
    for spell in ("Flame of Anor", "Prismatic Ending"):
        caryatid, bear = _cards("Sylvan Caryatid", "Grizzly Bears")
        caryatid.power = "5"
        me, opp = _control([spell], [caryatid, bear])
        assert caryatid in opp.zones.battlefield, spell
        assert bear not in opp.zones.battlefield, spell


def test_jeskai_control_teferi_bounces_legal_target_and_draws_once():
    caryatid, bear = _cards("Sylvan Caryatid", "Grizzly Bears")
    caryatid.power = "5"
    me, opp = _control(["Teferi, Time Raveler"], [caryatid, bear])
    assert caryatid in opp.zones.battlefield
    assert bear in opp.zones.hand
    assert len(me.zones.library) == 9, len(me.zones.library)   # one draw


def test_jeskai_control_teferi_draws_without_an_opponent():
    """Public main_phase path (no _match_opp): the -3 draw still happens."""
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me = GameState([], on_play=True)
    me.turn = 4
    me.zones.battlefield = _real("Plains", "Plains", "Island", "Mountain")
    me.zones.hand = _real("Teferi, Time Raveler")
    me.zones.library = _real(*["Island"] * 10)
    JeskaiControlMatchAPL().main_phase(me)
    assert not any(c.name == "Teferi, Time Raveler" for c in me.zones.hand)
    assert len(me.zones.library) == 9, len(me.zones.library)


def test_jeskai_control_casts_second_removal_while_a_target_remains():
    b1, b2 = _cards("Grizzly Bears", "Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me, opp = _match(_real("Mountain", "Mountain"),
                     _real("Galvanic Discharge", "Galvanic Discharge"), [b1, b2])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert b1 in opp.zones.graveyard and b2 in opp.zones.graveyard
    assert not any(c.name == "Galvanic Discharge" for c in me.zones.hand)


def test_jeskai_control_no_second_removal_once_targets_are_gone():
    (b1,) = _cards("Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me, opp = _match(_real("Mountain", "Mountain"),
                     _real("Galvanic Discharge", "Galvanic Discharge"), [b1])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert b1 in opp.zones.graveyard
    assert [c.name for c in me.zones.hand] == ["Galvanic Discharge"]


def test_jeskai_control_planeswalker_before_second_removal():
    """One removal in step 3, then Narset; a second Discharge doesn't starve her."""
    b1, b2 = _cards("Grizzly Bears", "Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me, opp = _match(_real("Island", "Island", "Mountain", "Mountain"),
                     _real("Narset, Parter of Veils", "Galvanic Discharge",
                           "Galvanic Discharge"), [b1, b2])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert any(c.name == "Narset, Parter of Veils" for c in me.zones.battlefield)
    assert [c.name for c in me.zones.hand] == ["Galvanic Discharge"]
    assert len(opp.zones.graveyard) == 1


def test_jeskai_control_narset_before_discharge_on_three_mana():
    """HEAD order: with only 3 mana, Narset is cast and Discharge is kept."""
    (b1,) = _cards("Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me, opp = _match(_real("Island", "Island", "Mountain"),
                     _real("Narset, Parter of Veils", "Galvanic Discharge"), [b1])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert any(c.name == "Narset, Parter of Veils" for c in me.zones.battlefield)
    assert [c.name for c in me.zones.hand] == ["Galvanic Discharge"]
    assert b1 in opp.zones.battlefield


def test_jeskai_control_casts_removal_drawn_this_turn():
    """Teferi draws a Discharge; fill-curve fires it at the Bear left behind."""
    b1, b2 = _cards("Grizzly Bears", "Grizzly Bears")
    from apl.jeskai_control_match import JeskaiControlMatchAPL
    me, opp = _match(_real("Plains", "Island", "Mountain", "Mountain"),
                     _real("Teferi, Time Raveler"), [b1, b2])
    me.zones.library.insert(0, _real("Galvanic Discharge")[0])
    JeskaiControlMatchAPL().main_phase_match(me, opp)
    assert not any(c.name == "Galvanic Discharge" for c in me.zones.hand)
    assert len(opp.zones.hand) == 1 and len(opp.zones.graveyard) == 1
    assert not any(c.name == "Grizzly Bears" for c in opp.zones.battlefield)


def test_jeskai_control_holds_targeted_removal_with_no_legal_target():
    """The registered deck's removal (Galvanic, Ending): no fill-curve cast at a hexproof board."""
    (caryatid,) = _cards("Sylvan Caryatid")
    me, opp = _control(["Galvanic Discharge", "Prismatic Ending"], [caryatid])
    assert sorted(c.name for c in me.zones.hand) == ["Galvanic Discharge", "Prismatic Ending"]
    assert getattr(me, "energy", 0) == 0 and caryatid in opp.zones.battlefield


def test_jeskai_control_flame_draws_two_at_an_empty_board():
    me, opp = _control(["Flame of Anor"], [])
    assert not any(c.name == "Flame of Anor" for c in me.zones.hand)
    assert len(me.zones.library) == 8, len(me.zones.library)   # draw-only mode
    assert opp.life == 20


def test_jeskai_control_phlage_skips_protection_and_ward():
    knight, ward, bear = _cards("Pro-Red Knight", "Adeline's Ward Bear", "Grizzly Bears")
    ward.power = "4"                                # biggest, but ward
    me, opp = _control(["Phlage, Titan of Fire's Fury"], [knight, ward, bear])
    assert opp.zones.graveyard == [bear], opp.zones.graveyard
    assert knight in opp.zones.battlefield and ward in opp.zones.battlefield


def test_domain_zoo_bolt_ranks_only_what_bolt_can_target():
    from apl.domain_zoo_match import DomainZooMatchAPL
    knight, bear = _cards("Pro-Red Knight", "Grizzly Bears")
    me, opp = _match(_real("Mountain"), _real("Lightning Bolt"), [knight, bear])
    me.mana_pool.add("R")
    DomainZooMatchAPL()._use_removal(me, opp)
    assert opp.zones.graveyard == [bear] and knight in opp.zones.battlefield


def test_eldrazi_tron_dismember_ranks_only_what_it_can_target():
    from apl.eldrazi_tron_match import EldraziTronMatchAPL
    knight, bear = _cards("Pro-Black Knight", "Grizzly Bears")
    me, opp = _match(_real("Wastes", "Wastes"), _real("Dismember"), [knight, bear])
    EldraziTronMatchAPL().main_phase_match(me, opp)
    assert opp.zones.graveyard == [bear], opp.zones.graveyard
    assert knight in opp.zones.battlefield


def _resolve(spell, opp_board, etb=False):
    from engine.card_effects import on_spell_resolve, on_etb
    me, opp = _match([], [], opp_board)
    (card,) = _real(spell)
    (on_etb if etb else on_spell_resolve)(me, card)
    return me, opp


def test_shared_handlers_spare_indestructible_and_skip_hexproof():
    for spell, etb in (("Wrath of the Skies", False), ("Lightning Bolt", False),
                       ("Solitude", True)):
        caryatid, myr, bear = _cards("Sylvan Caryatid", "Darksteel Myr", "Grizzly Bears")
        caryatid.power = myr.power = "5"
        me, opp = _resolve(spell, [caryatid, myr, bear], etb)
        if spell != "Wrath of the Skies":          # Wrath is not targeted
            assert caryatid in opp.zones.battlefield, spell
        if spell == "Solitude":                    # exile ignores indestructible
            assert opp.zones.exile == [myr] and bear in opp.zones.battlefield
        else:
            assert myr in opp.zones.battlefield, spell
            assert bear not in opp.zones.battlefield, spell


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except AssertionError as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
