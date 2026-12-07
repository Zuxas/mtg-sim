"""Keywords remember who gave them, and leaving the battlefield resets (#191).

1. Two effects give the same keyword and one ends: the card keeps it.
   Wildfire Wickerfolk has trample from delirium, Frostcliff Siege (Temur)
   then gives it trample for good, delirium ends: trample stays.
2. A permanent that leaves the battlefield loses its conditional bonus at
   once, not at the next continuous check.

Run: python tests/test_keyword_sources.py
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.card_handlers_verified import _frostcliff_siege_etb, _might_of_the_meek_spell
from engine.game_state import GameState
from engine.keywords import KWTag, tag_keywords
from engine.zones import leave_battlefield

WICKER = ("Haste\nDelirium — This creature gets +1/+1 and has trample as long as there are "
          "four or more card types among cards in your graveyard.")
DELIRIUM_GY = ("Land", "Instant", "Sorcery", "Creature")


def _wicker():
    c = Card(name="Wildfire Wickerfolk", mana_cost="", cmc=2, type_line="Creature",
             oracle_text=WICKER, power="3", toughness="2")
    c.tags = {Tag.CREATURE} | tag_keywords(c)
    return c


def _gs(*battlefield, gy=()):
    gs = GameState(mainboard=[], on_play=True)
    gs.zones.battlefield = list(battlefield)
    gs.zones.graveyard = [Card(name="x", mana_cost="", cmc=1, type_line=t) for t in gy]
    return gs


def test_lasting_grant_survives_the_condition_ending():
    w = _wicker()
    gs = _gs(w, gy=DELIRIUM_GY)
    gs._check_continuous()
    assert KWTag.TRAMPLE in w.tags
    _frostcliff_siege_etb(gs, Card(name="Frostcliff Siege", mana_cost="", cmc=3,
                                   type_line="Enchantment"))   # the real handler
    gs.zones.graveyard = []
    gs._check_continuous()
    assert (w.power, w.toughness) == ("3", "2"), "the +1/+1 still goes"
    assert KWTag.TRAMPLE in w.tags, "Frostcliff's trample stays"


def test_condition_alone_still_switches_off():
    w = _wicker()
    gs = _gs(w, gy=DELIRIUM_GY)
    gs._check_continuous()
    gs.zones.graveyard = []
    gs._check_continuous()
    assert KWTag.TRAMPLE not in w.tags


def test_printed_keyword_is_never_revoked():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature")
    c.tags = {KWTag.FLYING}
    c.grant_keyword(KWTag.FLYING, "eot")
    c.revoke_keyword(KWTag.FLYING, "eot")
    assert KWTag.FLYING in c.tags


def test_two_ending_sources():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature")
    c.grant_keyword(KWTag.FLYING, "a")
    c.grant_keyword(KWTag.FLYING, "b")
    c.revoke_keyword(KWTag.FLYING, "a")
    assert KWTag.FLYING in c.tags
    c.revoke_keyword(KWTag.FLYING, "b")
    assert KWTag.FLYING not in c.tags


def test_strip_then_regrant_starts_clean():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature")
    c.grant_keyword(KWTag.FLYING, "a")
    c.tags.discard(KWTag.FLYING)             # "loses all abilities"
    c.grant_keyword(KWTag.FLYING, "b")
    c.revoke_keyword(KWTag.FLYING, "b")
    assert KWTag.FLYING not in c.tags, "the stripped 'a' grant does not linger"


def test_copy_does_not_share_grants():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature")
    c.grant_keyword(KWTag.FLYING, "a")
    clone = copy.copy(c)
    clone.tags = set(c.tags)
    clone.grant_keyword(KWTag.FLYING, "b")
    c.revoke_keyword(KWTag.FLYING, "a")
    assert KWTag.FLYING not in c.tags


def test_dies_with_bonus_off_at_once():
    w = _wicker()
    gs = _gs(w, gy=DELIRIUM_GY)
    gs._check_continuous()
    assert (w.power, KWTag.TRAMPLE in w.tags) == ("4", True)
    leave_battlefield(gs, w)
    assert w in gs.zones.graveyard
    assert (w.power, w.toughness) == ("3", "2"), "printed power in the graveyard"
    assert KWTag.TRAMPLE not in w.tags and KWTag.HASTE in w.tags
    gs.zones.graveyard.remove(w)              # back again: the check turns it on once
    gs.zones.battlefield.append(w)
    gs._check_continuous()
    assert (w.power, w.toughness) == ("4", "3")


def test_pump_does_not_follow_to_graveyard():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature", power="2", toughness="2")
    c.tags = {Tag.CREATURE}
    gs = _gs(c)
    c.counters, c._pump_until_eot = 3, 3       # card_handlers_verified._pump_eot
    leave_battlefield(gs, c)
    assert (c.counters, c._pump_until_eot) == (0, 0)


def test_ending_grant_does_not_follow_to_hand():
    c = Card(name="x", mana_cost="", cmc=1, type_line="Creature")
    c.tags = {Tag.CREATURE}
    gs = _gs(c)
    c.grant_keyword(KWTag.UNBLOCKABLE, "eot")
    leave_battlefield(gs, c, "hand")
    assert KWTag.UNBLOCKABLE not in c.tags


# -- codex review round 1 ---------------------------------------------------

def _spell(name):
    return Card(name=name, mana_cost="", cmc=1, type_line="Instant")


def test_eot_grant_ends_at_cleanup_not_with_the_condition():
    """Might of the Meek (real handler) on a delirious Wickerfolk: delirium
    ending keeps the EOT trample; cleanup then ends it."""
    w = _wicker()
    gs = _gs(w, gy=DELIRIUM_GY)
    gs._check_continuous()
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    gs.zones.graveyard = []
    gs._check_continuous()
    assert KWTag.TRAMPLE in w.tags, "Might of the Meek lasts the turn"
    gs._cleanup_step()
    assert KWTag.TRAMPLE not in w.tags, "and ends at cleanup"


def test_cleanup_keeps_the_lasting_grant():
    w = _wicker()
    gs = _gs(w)
    _frostcliff_siege_etb(gs, Card(name="Frostcliff Siege", mana_cost="", cmc=3,
                                   type_line="Enchantment"))
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    gs._cleanup_step()
    assert KWTag.TRAMPLE in w.tags


def _bear():
    c = Card(name="Bear", mana_cost="", cmc=2, type_line="Creature", power="2", toughness="2")
    c.tags = {Tag.CREATURE}
    return c


def _tunnel():
    return Card(name="Escape Tunnel", mana_cost="", cmc=0, type_line="Land", tags={Tag.LAND})


def test_escape_tunnel_over_another_source_both_orders():
    for tunnel_first in (False, True):
        b, t = _bear(), _tunnel()
        gs = _gs(t, b)
        if tunnel_first:
            assert gs.escape_tunnel_unblockable(t, b)
            b.grant_keyword(KWTag.UNBLOCKABLE, "other")
        else:
            b.grant_keyword(KWTag.UNBLOCKABLE, "other")
            assert gs.escape_tunnel_unblockable(t, b)
        b.revoke_keyword(KWTag.UNBLOCKABLE, "other")
        assert KWTag.UNBLOCKABLE in b.tags, "the Tunnel still gives it this turn"
        gs._cleanup_step()
        assert KWTag.UNBLOCKABLE not in b.tags


def _land(name):
    return Card(name=name, mana_cost="", cmc=0, type_line="Land", tags={Tag.LAND})


def test_colonnade_loses_every_animation_keyword_at_cleanup():
    c = _land("Celestial Colonnade")
    gs = _gs(c)
    gs.mana_pool.add("C", 5)
    assert gs.activate_restless_lands() == [c]
    assert {KWTag.FLYING, KWTag.VIGILANCE} <= c.tags and c.has(Tag.CREATURE)
    gs._cleanup_step()
    assert not ({KWTag.FLYING, KWTag.VIGILANCE, Tag.CREATURE} & c.tags)
    assert (c.power, c.toughness, c.type_line) == (None, None, "Land")


def test_bounced_manland_comes_back_a_land_and_reactivates():
    a = _land("Restless Anchorage")
    gs = _gs(a)
    gs.mana_pool.add("C", 3)
    gs.activate_restless_lands()
    leave_battlefield(gs, a, "hand")
    assert not ({KWTag.FLYING, Tag.CREATURE} & a.tags)
    assert (a.power, a.toughness, a.type_line) == (None, None, "Land")
    gs.zones.hand.remove(a)
    gs.zones.battlefield.append(a)
    gs.mana_pool.add("C", 3)
    assert gs.activate_restless_lands() == [a]
    assert (a.power, a.toughness) == ("2", "3") and KWTag.FLYING in a.tags


def _beastbinder():
    c = Card(name="Azure Beastbinder", mana_cost="", cmc=2, type_line="Creature",
             power="2", toughness="2")
    c.tags = {Tag.CREATURE, KWTag.VIGILANCE}
    c.summoning_sickness = False
    return c


def _strip_in_combat(delirium_after):
    """Beastbinder attacks (real _resolve_combat) and strips a delirious
    Wickerfolk; delirium may end while stripped; strip ends; combat-start
    continuous check runs again."""
    from engine.match_runner import TwoPlayerGameState, _resolve_combat
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.turn = 4
    w = _wicker()
    w.tapped = True                         # no block: it must survive
    gs.bf_a, gs.bf_b = [_beastbinder()], [w]
    gs.gy_b = [Card(name="x", mana_cost="", cmc=1, type_line=t) for t in DELIRIUM_GY]
    with contextlib.redirect_stdout(io.StringIO()):
        _resolve_combat(gs, "a")
    assert w in gs.bf_b
    assert (w.power, w.toughness, KWTag.TRAMPLE in w.tags) == ("2", "2", False)
    if not delirium_after:
        gs.gy_b = []
    with contextlib.redirect_stdout(io.StringIO()):
        _resolve_combat(gs, "a")            # stripped: no bonus comes back
    assert (w.power, KWTag.TRAMPLE in w.tags) == ("2", False)
    w.restore_abilities()                   # match_runner, our next turn
    gs.bf_a = []
    with contextlib.redirect_stdout(io.StringIO()):
        _resolve_combat(gs, "a")
    return w


def test_beastbinder_restore_after_delirium_ended():
    w = _strip_in_combat(delirium_after=False)
    assert (w.power, w.toughness) == ("3", "2")
    assert KWTag.TRAMPLE not in w.tags and KWTag.HASTE in w.tags


def test_beastbinder_restore_while_delirium_holds():
    w = _strip_in_combat(delirium_after=True)
    assert (w.power, w.toughness) == ("4", "3") and KWTag.TRAMPLE in w.tags


def test_beastbinder_restores_an_ended_eot_grant_not():
    c = _bear()
    c.tags.add(KWTag.FLYING)                # printed
    c.grant_keyword(KWTag.TRAMPLE, "eot")
    c.strip_abilities((KWTag.FLYING, KWTag.TRAMPLE), "2", "2")
    c.revoke_source("eot")
    c.restore_abilities()
    assert KWTag.FLYING in c.tags and KWTag.TRAMPLE not in c.tags


# -- codex review round 2 ---------------------------------------------------

STRIP = (KWTag.FLYING, KWTag.TRAMPLE, KWTag.HASTE, KWTag.VIGILANCE)


def test_strip_regrant_expiry_keeps_printed_keyword():
    """Dreadmaw (printed trample) + Might, stripped, Might again, cleanup,
    strip ends: printed trample comes back, the Might grants do not."""
    d = _bear()
    d.tags.add(KWTag.TRAMPLE)                      # printed
    gs = _gs(d)
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    d.strip_abilities(STRIP, "2", "2")
    assert KWTag.TRAMPLE not in d.tags
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    assert KWTag.TRAMPLE in d.tags, "a grant after the strip shows"
    gs._cleanup_step()
    assert KWTag.TRAMPLE not in d.tags, "still stripped once Might ends"
    d.restore_abilities()
    assert KWTag.TRAMPLE in d.tags, "printed trample is back"
    d.grant_keyword(KWTag.TRAMPLE, "x")
    d.revoke_keyword(KWTag.TRAMPLE, "x")
    assert KWTag.TRAMPLE in d.tags


def test_lasting_holder_survives_a_grant_while_stripped():
    w = _wicker()
    gs = _gs(w)
    _frostcliff_siege_etb(gs, Card(name="Frostcliff Siege", mana_cost="", cmc=3,
                                   type_line="Enchantment"))
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    w.strip_abilities(STRIP, "2", "2")
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    gs._cleanup_step()
    w.restore_abilities()
    assert KWTag.TRAMPLE in w.tags, "Frostcliff still gives it"


def test_stripped_eot_grant_that_ends_is_not_restored():
    c = _bear()
    gs = _gs(c)
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    c.strip_abilities(STRIP, "2", "2")
    gs._cleanup_step()
    c.restore_abilities()
    assert KWTag.TRAMPLE not in c.tags


def test_stripped_colonnade_restores_land_not_old_4_4():
    c = _land("Celestial Colonnade")
    gs = _gs(c)
    gs.mana_pool.add("C", 5)
    gs.activate_restless_lands()
    c.strip_abilities(STRIP, "2", "2")
    gs._cleanup_step()
    c.restore_abilities()
    assert (c.power, c.toughness, c.type_line) == (None, None, "Land")
    assert not ({KWTag.FLYING, KWTag.VIGILANCE, Tag.CREATURE} & c.tags)
    leave_battlefield(gs, c, "hand")
    assert (c.power, c.toughness) == (None, None)


def test_skycoach_copy_has_its_own_keywords():
    """Real Skycoach handler makes a prepared copy; Might targets one."""
    from engine.card_handlers_verified import _skycoach_conductor_etb
    sc = Card(name="Skycoach Conductor", mana_cost="", cmc=3, type_line="Creature",
              power="2", toughness="3")
    sc.tags = {Tag.CREATURE}
    gs = _gs(sc)
    gs.mana_pool.add("U", 3)
    _skycoach_conductor_etb(gs, sc)
    copy_ = next(c for c in gs.zones.battlefield if c is not sc)
    assert copy_.tags is not sc.tags
    copy_.power = "1"                              # Might picks sc
    _might_of_the_meek_spell(gs, _spell("Might of the Meek"))
    assert KWTag.TRAMPLE in sc.tags and KWTag.TRAMPLE not in copy_.tags
    leave_battlefield(gs, sc, "hand")
    assert {KWTag.FLYING, KWTag.VIGILANCE} <= copy_.tags


def test_goryo_haste_ends_when_it_leaves():
    from engine.card_handlers_verified import _goryos_vengeance_spell
    for printed in (False, True):
        t = Card(name="Griselbrand", mana_cost="", cmc=8,
                 type_line="Legendary Creature", power="7", toughness="7")
        t.tags = {Tag.CREATURE} | ({KWTag.HASTE} if printed else set())
        gs = _gs()
        gs.zones.graveyard = [t]
        _goryos_vengeance_spell(gs, _spell("Goryo's Vengeance"))
        assert t in gs.zones.battlefield and KWTag.HASTE in t.tags
        leave_battlefield(gs, t, "hand")
        assert (KWTag.HASTE in t.tags) == printed


# -- codex review round 2: handlers read stats before the card leaves ----------

def _vs_delirious_wicker(*opp_extra):
    """Our side vs an opponent with a delirious 4/3 Wickerfolk."""
    w = _wicker()
    opp = _gs(w, *opp_extra, gy=DELIRIUM_GY)
    opp._check_continuous()
    assert (w.power, w.toughness) == ("4", "3")
    gs = _gs()
    gs._match_opp = opp
    logs = []
    gs._log = logs.append
    return gs, opp, w, logs


def test_disciple_of_freyalise_uses_power_on_the_battlefield():
    from engine.card_handlers_verified import _disciple_of_freyalise_etb
    w = _wicker()
    gs = _gs(w, gy=DELIRIUM_GY)
    gs._check_continuous()
    gs.zones.library = [_spell("x") for _ in range(10)]
    life = gs.life
    disciple = Card(name="Disciple of Freyalise", mana_cost="", cmc=6, type_line="Creature",
                    power="3", toughness="3")
    gs.zones.battlefield.append(disciple)
    _disciple_of_freyalise_etb(gs, disciple)
    assert w in gs.zones.graveyard and (w.power, w.toughness) == ("3", "2")
    assert gs.life == life + 4 and len(gs.zones.library) == 6


def test_meltstriders_resolve_return_damage_uses_power_on_the_battlefield():
    from engine.card_handlers_verified import _meltstriders_resolve_etb
    gs, opp, w, _ = _vs_delirious_wicker()
    b = _bear()
    b.power = "3"                                 # a 3/2: kills the 4/3, takes 4
    gs.zones.battlefield = [b]
    _meltstriders_resolve_etb(gs, _spell("Meltstrider's Resolve"))
    assert w in opp.zones.graveyard and b in gs.zones.graveyard, "fight kills both"


def test_shatterskull_smashing_spends_damage_on_the_battlefield():
    from engine.card_handlers_verified import _shatterskull_smashing_spell
    b = _bear()
    gs, opp, w, _ = _vs_delirious_wicker(b)
    _shatterskull_smashing_spell(gs, _spell("Shatterskull Smashing"))
    assert w in opp.zones.graveyard
    assert b in opp.zones.battlefield, "4 damage: 3 to the 4/3, 1 left is not enough for a 2/2"


def test_galvanic_discharge_logs_what_it_paid():
    from engine.card_handlers_verified import _galvanic_discharge_spell
    gs, opp, w, logs = _vs_delirious_wicker()
    _galvanic_discharge_spell(gs, _spell("Galvanic Discharge"))
    assert w in opp.zones.graveyard and gs.energy == 0
    assert any("pay 3 energy" in m for m in logs), logs


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
