"""Modern match pilots resolve these cards as their Oracle text says (#196).

World Breaker exiles an artifact, enchantment or land (no creatures).
Devourer of Destiny and Ugin, Eye of the Storms exile a coloured permanent.
Expedition Map costs {1} to cast and {2}, tap, sacrifice to find a land.
Galvanic Discharge deals the energy you pay, never to a player.
Orim's Chant, kicked, stops attacks before they are declared.
Fatal Push reaches mana value 4 with revolt. Thoughtseize takes a nonland card.

Cards are built by hand: no Scryfall data needed.
Run: python tests/test_modern_pilot_card_text.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card
from engine.game_state import GameState
from engine.match_state import is_colored
from apl.eldrazi_ramp_match import EldraziRampMatchAPL
from apl.eldrazi_tron_match import EldraziTronMatchAPL
from apl.jeskai_blink_match import JeskaiBlinkMatchAPL
from apl.jeskai_control_match import JeskaiControlMatchAPL
from apl.goryos_match import GoryosMatchAPL
from apl.match_apl import MatchAPL
from engine.match_engine import run_match


def C(name, type_line, cost="", cmc=0, colors=(), p=None, t=None):
    return Card(name=name, mana_cost=cost, cmc=cmc, type_line=type_line,
                power=p, toughness=t, colors=list(colors))


def bear(name="Bear", cmc=2, colors=("G",), p="2", t="2"):
    return C(name, "Creature - Bear", "{1}{G}", cmc, colors, p, t)


def construct():
    return C("Construct", "Artifact Creature - Construct", "", 0, (), "4", "4")


def land(name="Forest"):
    return C(name, "Basic Land - Forest" if name == "Forest" else "Land - Urza's")


def game(hand, opp_bf=(), opp_hand=()):
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp, opp._match_opp = opp, gs
    gs.turn = 5
    gs.land_played = True
    gs.zones.hand = list(hand)
    gs.zones.library = [land() for _ in range(5)]
    opp.zones.battlefield = list(opp_bf)
    opp.zones.hand = list(opp_hand)
    return gs, opp


def test_world_breaker_never_exiles_a_creature():
    wb = C("World Breaker", "Creature - Eldrazi", "{6}{G}", 7, (), "5", "7")
    b, f = bear(), land()
    gs, opp = game([wb], [b, f])
    gs.mana_pool.flex = 7
    EldraziRampMatchAPL().main_phase_match(gs, opp)
    assert b in opp.zones.battlefield, "World Breaker exiled a creature"
    assert f in opp.zones.exile, "World Breaker should exile the land"
    # an artifact creature is an artifact: legal, and taken before a land
    wb2, k, f2 = (C("World Breaker", "Creature - Eldrazi", "{6}{G}", 7, (), "5", "7"),
                  construct(), land())
    gs, opp = game([wb2], [k, f2])
    gs.mana_pool.flex = 7
    EldraziRampMatchAPL().main_phase_match(gs, opp)
    assert k in opp.zones.exile and f2 in opp.zones.battlefield


def _colour_check(apl_cls, name, cost, b=None):
    card = C(name, "Creature - Eldrazi" if "Devourer" in name else
             "Legendary Planeswalker - Ugin", cost, 7, (), "6", "6")
    k, b = construct(), b or bear()
    gs, opp = game([card], [k, b])
    gs.mana_pool.flex = 7
    apl_cls().main_phase_match(gs, opp)
    assert card in gs.zones.battlefield, f"{name} was not cast"
    assert k in opp.zones.battlefield, f"{apl_cls.__name__} {name} exiled a colourless permanent"
    assert b in opp.zones.exile, f"{apl_cls.__name__} {name} should exile {b.name}"


def test_devourer_and_ugin_take_a_coloured_permanent():
    for cls in (EldraziRampMatchAPL, EldraziTronMatchAPL):
        _colour_check(cls, "Devourer of Destiny", "{5}{C}{C}")
        _colour_check(cls, "Ugin, Eye of the Storms", "{7}")


def _fable_goblin():
    """The red Goblin Shaman from Fable chapter I, through the real saga code."""
    from engine.sagas import _fable_chapter_i
    g = GameState(mainboard=[], on_play=False)
    _fable_chapter_i(C("Fable of the Mirror-Breaker", "Enchantment - Saga"), g)
    return next(c for c in g.zones.battlefield if c.name == "Goblin Shaman")


def _reflection():
    """Reflection of Kiki-Jiki from Jeskai Blink's own Fable chapter III."""
    g, _ = game([])
    g.zones.hand, g.zones.battlefield = [], [C("Fable of the Mirror-Breaker",
                                               "Enchantment - Saga")]
    apl = JeskaiBlinkMatchAPL()
    apl._fable_chapter = 2
    apl.main_phase_match(g, None)
    return next(c for c in g.zones.battlefield if c.name == "Reflection of Kiki-Jiki")


def test_devourer_and_ugin_take_pilot_made_red_permanents():
    for make in (_fable_goblin, _reflection):
        assert is_colored(make()), make.__name__
        for cls in (EldraziRampMatchAPL, EldraziTronMatchAPL):
            _colour_check(cls, "Devourer of Destiny", "{5}{C}{C}", make())
            _colour_check(cls, "Ugin, Eye of the Storms", "{7}", make())


def _boros_cats():
    """The white Cat tokens Boros Energy makes, each through its real path."""
    from engine.card_handlers_verified import _ajani_nacatl_pariah_etb
    from engine.planeswalkers import _ajani_avenger_zero
    from apl.boros_energy_match import BorosEnergyMatchAPL
    out = []
    g, _ = game([])
    _ajani_nacatl_pariah_etb(g, C("Ajani, Nacatl Pariah", "Legendary Creature - Cat"))
    out.append(g.zones.battlefield[-1])
    g, _ = game([])
    _ajani_avenger_zero(C("Ajani, Nacatl Avenger", "Legendary Planeswalker - Ajani"), g)
    out.append(g.zones.battlefield[-1])
    g, opp = game([])
    apl = BorosEnergyMatchAPL()
    apl._ajani_pw_active, apl._ajani_pw_loyalty = True, 3
    apl.main_phase_match(g, opp)
    out.append(next(c for c in g.zones.battlefield if c.name == "Cat Warrior Token"))
    g, _ = game([])
    g.zones.battlefield.append(C("Ocelot Pride", "Creature - Cat Wizard", colors=("W",)))
    apl = BorosEnergyMatchAPL()
    apl._gained_life_this_turn = True
    apl._simulate_end_step(g)
    out.append(next(c for c in g.zones.battlefield if c.name == "Cat Token"))
    return out


def test_devourer_and_ugin_take_boros_white_cat_tokens():
    for cat in _boros_cats():
        assert cat.colors == ["W"], (cat.name, cat.colors)
        for cls in (EldraziRampMatchAPL, EldraziTronMatchAPL):
            _colour_check(cls, "Devourer of Destiny", "{5}{C}{C}", cat)
            _colour_check(cls, "Ugin, Eye of the Storms", "{7}", cat)


def test_two_faced_card_reads_its_face_colour():
    fable = C("Fable of the Mirror-Breaker", "Enchantment - Saga")
    assert not fable.colors
    fable.front_face = {"colors": ["R"]}
    assert is_colored(fable)
    assert not is_colored(construct()) and not is_colored(land())


def _map_game(mana):
    m = C("Expedition Map", "Artifact", "{1}", 1)
    gs, _ = game([m])
    gs.zones.battlefield = [land("Urza's Tower"), land("Urza's Power Plant")]
    for x in gs.zones.battlefield:
        x.tapped = True                 # the mana below is all there is
    mine = land("Urza's Mine")
    gs.zones.library = [land() for _ in range(4)] + [mine]
    gs.mana_pool.C = mana
    EldraziTronMatchAPL().main_phase_match(gs, None)
    return gs, m, mine


def test_expedition_map_is_cast_then_cracked_for_a_land():
    gs, m, mine = _map_game(1)          # {1}: cast only, nothing found or drawn
    assert m in gs.zones.battlefield and gs.zones.hand == [], gs.zones.hand
    assert len(gs.zones.library) == 5
    gs, m, mine = _map_game(3)          # {1} + {2}: cast and crack the same turn
    assert m in gs.zones.graveyard
    assert gs.revolt_active(), "sacrificing Map is a permanent leaving (revolt)"
    assert gs.zones.hand == [mine], "Map should find the missing Tron piece"
    assert len(gs.zones.library) == 4


def test_galvanic_discharge_pays_energy_and_never_hits_face():
    gd = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
    b = bear()
    gs, opp = game([gd], [b])
    gs.mana_pool.add("R", 1)
    JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
    assert b in opp.zones.graveyard
    assert gs.energy == 1, f"3 gained, 2 paid: expected 1 left, got {gs.energy}"
    big = bear("Big", 5, ("G",), "5", "5")
    gd2 = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
    gs, opp = game([gd2], [big])
    gs.mana_pool.add("R", 1)
    JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
    assert gd2 in gs.zones.hand, "nothing it can kill: Discharge should stay in hand"
    assert gs.damage_dealt == 0 and opp.life == 20


def test_galvanic_discharge_kills_a_planeswalker():
    gd = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
    pw = Card(name="Walker", mana_cost="{2}{B}", cmc=3,
              type_line="Legendary Planeswalker - Test", loyalty=3, colors=["B"])
    gs, opp = game([gd], [pw])
    gs.mana_pool.add("R", 1)
    JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
    assert pw in opp.zones.graveyard, "Discharge should kill a 3-loyalty planeswalker"
    assert gs.energy == 0


def test_discharge_energy_left_over_pays_for_wrath():
    gd = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
    wrath = C("Wrath of the Skies", "Sorcery", "{X}{W}{W}", 2, ("W",))
    b, big = bear(), bear("Big", 3, ("G",), "5", "6")
    gs, opp = game([gd, wrath], [b, big])
    gs.energy = 2                       # +3 = 5; pays 2 for the bear, keeps 3
    gs.mana_pool.add("R", 1)
    gs.mana_pool.add("W", 2)            # {W}{W}: Wrath with X=0
    JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
    assert b in opp.zones.graveyard and wrath in gs.zones.graveyard, gs.zones.hand
    assert big in opp.zones.graveyard and gs.energy == 0, gs.energy


def test_wrath_needs_white_mana_and_keeps_energy_if_unpaid():
    gd = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
    wrath = C("Wrath of the Skies", "Sorcery", "{X}{W}{W}", 2, ("W",))
    b, big = bear(), bear("Big", 3, ("G",), "5", "6")
    gs, opp = game([gd, wrath], [b, big])
    gs.energy = 2
    gs.mana_pool.add("R", 3)            # three mana, no white
    JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
    assert b in opp.zones.graveyard     # Discharge still resolves
    assert wrath in gs.zones.hand and big in opp.zones.battlefield, "free Wrath"
    assert gs.energy == 3 and gs.mana_pool.R == 2, (gs.energy, gs.mana_pool.R)


def _mutavault(animate):
    mv = C("Mutavault", "Land")
    opp = GameState(mainboard=[], on_play=False)
    opp.zones.battlefield = [mv]
    if animate:
        opp.mana_pool.flex = 1
        assert opp.activate_restless_lands() == [mv]
    return mv, opp.zones.battlefield


def test_removal_hits_an_animated_land_only():
    for animate in (True, False):
        mv, bf = _mutavault(animate)
        gd = C("Galvanic Discharge", "Instant", "{R}", 1, ("R",))
        gs, opp = game([gd], bf)
        gs.mana_pool.add("R", 1)
        JeskaiBlinkMatchAPL().main_phase_match(gs, opp)
        assert (mv in opp.zones.graveyard) == animate, f"Discharge animate={animate}"
        mv, bf = _mutavault(animate)
        push = C("Fatal Push", "Instant", "{B}", 1, ("B",))
        gs, opp = game([push], bf)
        gs.mana_pool.add("B", 1)
        GoryosMatchAPL().main_phase_match(gs, opp)
        assert (mv in opp.zones.graveyard) == animate, f"Push animate={animate}"


def test_impending_obeys_the_chant_lock():
    ov = C("Overlord of the Hauntwoods", "Enchantment Creature - Avatar Horror",
           "{3}{G}{G}", 5, ("G",), "6", "5")
    gs, _ = game([ov])
    gs.mana_pool.flex = 5
    gs.cant_cast_spells = True
    assert not gs.cast_spell_impending(ov)
    assert ov in gs.zones.hand and gs.mana_pool.flex == 5


def test_amulet_titan_trigger_needs_a_declared_attack():
    from apl.amulet_titan_match import AmuletTitanMatchAPL
    titan = C("Primeval Titan", "Creature - Giant", "{4}{G}{G}", 6, ("G",), "6", "6")
    titan.summoning_sickness = False
    gs, opp = game([])
    gs.zones.battlefield = [titan]
    apl = AmuletTitanMatchAPL()
    apl.inner.reset_turn()              # main_phase_match does this each turn
    fired = []
    apl.inner._titan_attack = lambda g: fired.append(1)
    apl.main_phase2(gs)                 # Chant: the loop never declared
    assert not fired, "Titan trigger without an attack"
    assert titan in apl.declare_attackers(gs, opp)
    apl.main_phase2(gs)
    assert fired == [1]
    # Spell lock: the pilot's by-hand Summoner's Pact must not go; lands do.
    for locked in (False, True):
        pact = C("Summoner's Pact", "Instant", "{0}", 0, ("G",))
        f = land()
        gs, opp = game([pact, f])
        t1 = C("Primeval Titan", "Creature - Giant", "{4}{G}{G}", 6, ("G",), "6", "6")
        t1.summoning_sickness = False
        gs.zones.battlefield = [t1] + [land() for _ in range(6)]
        gs.zones.library.append(C("Primeval Titan", "Creature - Giant",
                                  "{4}{G}{G}", 6, ("G",), "6", "6"))
        gs.mana_pool.add("G", 6)
        gs.cant_cast_spells = locked
        apl = AmuletTitanMatchAPL()
        apl.inner.reset_turn()
        apl._resync(gs)
        apl.main_phase2(gs)
        assert (pact in gs.zones.hand) == locked, f"Pact locked={locked}"
        assert f in gs.zones.battlefield, "land drop lost"
    # ...but the Analyst loop is abilities only: it still wins under the lock
    gs, opp = game([])
    gs.zones.battlefield = [C("Amulet of Vigor", "Artifact"), C("Shifting Woodland", "Land"),
                            C("Lotus Field", "Land"), C("Lotus Field", "Land")]
    gs.zones.graveyard = [C("Aftermath Analyst", "Creature - Elf", "{1}{G}", 2, ("G",), "1", "3")]
    gs.cant_cast_spells = True
    apl = AmuletTitanMatchAPL()
    apl.inner.reset_turn()
    apl.inner._delirium_types = {"land", "creature", "instant", "artifact"}
    apl.main_phase2(gs)
    assert gs.damage_dealt >= 20, "Analyst loop blocked by the spell lock"


def test_amulet_titan_hanweir_haste_declares_and_triggers():
    """Ready Titan, Hanweir-hasted new Titan: declared and triggers. A new
    Titan without haste: neither. Chant (no declaration): no trigger."""
    from apl.amulet_titan_match import AmuletTitanMatchAPL
    from engine.keywords import KWTag
    for sick, haste, chant, want in ((False, False, False, True),
                                     (True, True, False, True),
                                     (True, False, False, False),
                                     (True, True, True, False)):
        titan = C("Primeval Titan", "Creature - Giant", "{4}{G}{G}", 6, ("G",), "6", "6")
        titan.summoning_sickness = sick
        gs, opp = game([])
        gs.zones.battlefield = [titan, C("Hanweir Battlements", "Land")]
        apl = AmuletTitanMatchAPL()
        apl.inner.reset_turn()
        apl._resync(gs)
        if haste:                       # the pilot's real Hanweir activation
            gs.mana_pool.add("R", 1)
            apl.inner._activate_haste(gs)
            assert KWTag.HASTE in titan.tags
        fired = []
        apl.inner._titan_attack = lambda g: fired.append(1)
        if not chant:
            assert (titan in apl.declare_attackers(gs, opp)) == want
        apl.main_phase2(gs)
        assert bool(fired) == want, (sick, haste, chant)


def test_aftermath_analyst_sacrifice_under_the_chant_lock():
    """Sacrificing Analyst is an ability: it returns the lands under a kicked
    Orim's Chant, and the Scapeshift the pilot follows it with stays in hand
    (unlocked, the same board casts it)."""
    from apl.amulet_titan_match import AmuletTitanMatchAPL
    for locked in (False, True):
        analyst = C("Aftermath Analyst", "Creature - Elf", "{1}{G}", 2, ("G",), "1", "3")
        shift = C("Scapeshift", "Sorcery", "{2}{G}{G}", 4, ("G",))
        f1, f2 = land(), land()
        gs, opp = game([shift])
        gs.zones.battlefield = ([analyst, C("Amulet of Vigor", "Artifact")]
                                + [land() for _ in range(4)])
        gs.zones.library += [C("Lotus Field", "Land"), C("Lotus Field", "Land"),
                             C("Simic Growth Chamber", "Land")]
        gs.zones.graveyard = [f1, f2]
        gs.mana_pool.add("G", 10)
        gs.cant_cast_spells = locked
        apl = AmuletTitanMatchAPL()
        apl.inner.reset_turn()
        apl.main_phase2(gs)
        assert analyst in gs.zones.graveyard, f"Analyst not sacrificed, locked={locked}"
        assert (shift in gs.zones.hand) == locked, f"Scapeshift locked={locked}"
        if locked:                      # unlocked, Scapeshift sacrifices them again
            assert f1 in gs.zones.battlefield and f2 in gs.zones.battlefield
    # Loop all there but Analyst: the hunt moves Pact by hand, so not locked.
    for locked in (False, True):
        pact = C("Summoner's Pact", "Instant", "{0}", 0, ("G",))
        gs, opp = game([pact])
        gs.zones.battlefield = [C("Amulet of Vigor", "Artifact"), C("Shifting Woodland", "Land"),
                                C("Lotus Field", "Land"), C("Lotus Field", "Land"),
                                land(), land()]
        an = C("Aftermath Analyst", "Creature - Elf", "{1}{G}", 2, ("G",), "1", "3")
        gs.zones.library.append(an)
        gs.cant_cast_spells = locked
        apl = AmuletTitanMatchAPL()
        apl.inner.reset_turn()
        apl.inner._delirium_types = {"land", "creature", "instant", "artifact"}
        apl._resync(gs)
        apl.inner._check_analyst_loop_win(gs)
        # (the hunt leaves Pact itself in hand: watch the Analyst it fetches)
        assert (an in gs.zones.library) == locked, f"hunt Pact locked={locked}"


def test_orims_chant_kicked_stops_attacks():
    chant = C("Orim's Chant", "Instant", "{W}", 1, ("W",))
    gs, opp = game([chant])
    opp.zones.battlefield = [bear("Big", 5, ("G",), "5", "5")]
    gs.mana_pool.add("W", 2)
    JeskaiControlMatchAPL().beginning_of_combat(gs, opp)
    assert chant in gs.zones.graveyard and getattr(opp, "creatures_cant_attack", False)
    assert getattr(opp, "cant_cast_spells", False)
    # one W: cannot kick it, so it is not cast
    chant2 = C("Orim's Chant", "Instant", "{W}", 1, ("W",))
    gs, opp = game([chant2])
    opp.zones.battlefield = [bear("Big", 5, ("G",), "5", "5")]
    gs.mana_pool.add("W", 1)
    JeskaiControlMatchAPL().beginning_of_combat(gs, opp)
    assert chant2 in gs.zones.hand and not getattr(opp, "creatures_cant_attack", False)


def test_orims_chant_counts_a_hanweir_hasted_titan():
    """Jeskai at 6 life, {W}{W} up, a new Titan as the only attacker. With
    Hanweir haste Amulet declares it, so Chant must be cast; without haste
    it can't attack, so Chant stays in hand."""
    from apl.amulet_titan_match import AmuletTitanMatchAPL
    for haste in (True, False):
        chant = C("Orim's Chant", "Instant", "{W}", 1, ("W",))
        gs, amu = game([chant])
        gs.life = 6
        gs.mana_pool.add("W", 2)
        titan = C("Primeval Titan", "Creature - Giant", "{4}{G}{G}", 6, ("G",), "6", "6")
        titan.summoning_sickness = True
        amu.zones.battlefield = [titan, C("Hanweir Battlements", "Land")]
        apl = AmuletTitanMatchAPL()
        apl.inner.reset_turn()
        apl._resync(amu)
        if haste:
            amu.mana_pool.add("R", 1)
            apl.inner._activate_haste(amu)
        assert (titan in apl.declare_attackers(amu, gs)) == haste
        JeskaiControlMatchAPL().beginning_of_combat(gs, amu)
        assert (chant in gs.zones.graveyard) == haste, f"haste={haste}"


def test_goryos_ephemerate_rebound_gives_revolt():
    """Goryo's + Ephemerate on Atraxa; next turn the rebound blinks it, a
    permanent left, so Fatal Push reaches a mana value 3 creature."""
    goryo = C("Goryo's Vengeance", "Instant - Arcane", "{1}{B}", 2, ("B",))
    eph = C("Ephemerate", "Instant", "{W}", 1, ("W",))
    atraxa = C("Atraxa, Grand Unifier", "Legendary Creature - Phyrexian Angel",
               "{3}{G}{W}{U}{B}", 7, ("G", "W", "U", "B"), "7", "7")
    gs, opp = game([goryo, eph])
    gs.zones.library = [land() for _ in range(20)]
    gs.zones.graveyard = [atraxa]
    gs.mana_pool.add("B", 2); gs.mana_pool.add("W", 1)
    apl = GoryosMatchAPL()
    apl.main_phase_match(gs, opp)
    assert atraxa in gs.zones.battlefield and gs.revolt_active(), "blink is a leave"
    gs._cleanup_step()
    assert not gs.revolt_active()
    push = C("Fatal Push", "Instant", "{B}", 1, ("B",))
    three = bear("Three", 3, ("G",), "3", "3")
    gs.zones.hand = [push]
    gs.mana_pool.add("B", 1)
    opp.zones.battlefield = [three]
    apl.main_phase_match(gs, opp)          # rebound fires first, then Push
    assert three in opp.zones.graveyard, "rebound blink did not give revolt"


class _Attacker(MatchAPL):
    """Plays a land a turn; from turn 2 has a ready 5/5. Records every attack
    declaration and tries one free spell in each main phase."""
    name = "Attacker"

    def __init__(self, stepped):
        self.WANTS_INSTANT_COMBAT = stepped
        self.declared, self.casts = [], []

    def keep(self, hand, mulligans, on_play):
        return True

    def bottom(self, hand, n):
        return hand[:n]

    def main_phase(self, gs):
        pass

    def main_phase_match(self, gs, opp):
        for c in gs.zones.hand:
            if c.is_land() and gs.play_land(c):
                break
        if gs.turn >= 2 and not any(c.name == "Beast" for c in gs.zones.battlefield):
            beast = C("Beast", "Creature - Beast", "", 0, ("G",), "5", "5")
            beast.turn_entered, beast.summoning_sickness = 0, False
            gs.zones.battlefield.append(beast)
        self._try_cast(gs, "main1")

    def main_phase2(self, gs):
        self._try_cast(gs, "main2")

    def _try_cast(self, gs, phase):
        trinket = C("Trinket", "Artifact", "{0}", 0)
        gs.zones.hand.append(trinket)
        self.casts.append((gs.turn, phase, gs.cast_spell(trinket)))
        if trinket in gs.zones.hand:
            gs.zones.hand.remove(trinket)

    def declare_attackers(self, gs, opp):
        self.declared.append(gs.turn)
        return [c for c in gs.zones.battlefield if c.name == "Beast"]

    def declare_blockers(self, gs, opp, attackers):
        return {}


class _Defender(JeskaiControlMatchAPL):
    """Jeskai Control that only plays lands and holds its Chants."""
    def __init__(self):
        super().__init__()
        self.chanted = []

    def keep(self, hand, mulligans, on_play):
        return True

    def main_phase_match(self, gs, opp):
        for c in gs.zones.hand:
            if c.is_land() and gs.play_land(c):
                break

    def main_phase2(self, gs):
        pass

    def end_step_actions(self, gs, opp):
        pass

    def declare_blockers(self, gs, opp, attackers):
        return {}

    def beginning_of_combat(self, gs, opp):
        n = sum(c.name == "Orim's Chant" for c in gs.zones.graveyard)
        super().beginning_of_combat(gs, opp)
        if sum(c.name == "Orim's Chant" for c in gs.zones.graveyard) > n:
            self.chanted.append(opp.turn)   # the attacking player's turn


def test_orims_chant_through_the_match_loop_both_combat_modes():
    for stepped in (False, True):
        atk, dfn = _Attacker(stepped), _Defender()
        deck_a = [land("Forest") for _ in range(40)]
        deck_b = ([C("Plains", "Basic Land - Plains") for _ in range(8)]
                  + [C("Orim's Chant", "Instant", "{W}", 1, ("W",)) for _ in range(6)])
        run_match(atk, deck_a, dfn, deck_b, on_play=True, max_turns=6, seed=7)
        assert dfn.chanted, f"stepped={stepped}: Chant never cast"
        t = dfn.chanted[0]
        assert t not in atk.declared, f"stepped={stepped}: attack declared under Chant"
        assert (t, "main1", True) in atk.casts          # cast before the Chant
        assert (t, "main2", False) in atk.casts, atk.casts   # locked after it
        # both restrictions end with the turn: next turn casts and attacks again
        assert t < 6
        assert (t + 1, "main1", True) in atk.casts, atk.casts
        assert t + 1 in atk.declared or t + 1 in dfn.chanted, (atk.declared, dfn.chanted)


def test_fatal_push_revolt():
    for revolt in (False, True):
        push = C("Fatal Push", "Instant", "{B}", 1, ("B",))
        three = bear("Three", 3, ("G",), "3", "3")
        gs, opp = game([push], [three])
        gs.mana_pool.add("B", 1)
        if revolt:
            gs.permanent_left()
        GoryosMatchAPL().main_phase_match(gs, opp)
        assert (three in opp.zones.graveyard) == revolt, f"revolt={revolt}"


def test_thoughtseize_takes_no_land():
    ts = C("Thoughtseize", "Sorcery", "{B}", 1, ("B",))
    f = land()
    gs, opp = game([ts], opp_hand=[f])
    gs.mana_pool.add("B", 1)
    GoryosMatchAPL().main_phase_match(gs, opp)
    assert opp.zones.hand == [f], "Thoughtseize took a land"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_modern_pilot_card_text: OK")
