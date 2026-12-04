"""Escape Tunnel: "{T}, Sacrifice this land: Target creature with power 2 or
less can't be blocked this turn." Run: python tests/test_escape_tunnel_unblockable.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
from engine.keywords import KWTag
from apl.mono_green_landfall_standard_match import MonoGreenLandfallStandardMatchAPL


def _creature(name, power, toughness=2):
    c = Card(name=name, mana_cost="{G}", cmc=1, type_line="Creature",
             power=power, toughness=toughness, tags={Tag.CREATURE})
    c.summoning_sickness = False
    return c


def _tunnel():
    return Card(name="Escape Tunnel", mana_cost="", cmc=0, type_line="Land",
                tags={Tag.LAND})


def _gs(library=()):
    gs = GameState([])
    gs.zones.library.extend(library)
    return gs


def test_ability_makes_small_creature_unblockable_until_cleanup():
    gs = _gs()
    t, c = _tunnel(), _creature("Bear", 2)
    gs.zones.battlefield += [t, c]
    assert gs.escape_tunnel_unblockable(t, c)
    assert t not in gs.zones.battlefield and t in gs.zones.graveyard
    assert KWTag.UNBLOCKABLE in c.tags
    gs._cleanup_step()
    assert KWTag.UNBLOCKABLE not in c.tags


def test_printed_unblockable_survives_cleanup():
    gs = _gs()
    t, c = _tunnel(), _creature("Slither Blade", 1)
    c.tags.add(KWTag.UNBLOCKABLE)
    gs.zones.battlefield += [t, c]
    assert gs.escape_tunnel_unblockable(t, c)
    gs._cleanup_step()
    assert KWTag.UNBLOCKABLE in c.tags


def test_ability_refuses_power_three_and_tapped_tunnel():
    gs = _gs()
    t, big, small = _tunnel(), _creature("Big", 3), _creature("Small", 1)
    gs.zones.battlefield += [t, big, small]
    assert not gs.escape_tunnel_unblockable(t, big)
    assert t in gs.zones.battlefield and KWTag.UNBLOCKABLE not in big.tags
    t.tapped = True
    assert not gs.escape_tunnel_unblockable(t, small)


def test_pilot_goes_unblockable_only_for_lethal_through_a_blocker():
    apl = MonoGreenLandfallStandardMatchAPL()
    forest = Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest",
                  tags={Tag.LAND})
    for opp_life, expect_sneak in ((2, True), (20, False)):
        gs, opp = _gs([forest]), _gs()
        opp.life = opp_life
        opp.zones.battlefield.append(_creature("Wall", 0, 4))
        t, c = _tunnel(), _creature("Bear", 2)
        gs.zones.battlefield.append(c)
        gs.zones.hand.append(t)
        apl._land_drops(gs, False, opp)
        assert (KWTag.UNBLOCKABLE in c.tags) == expect_sneak, opp_life
        assert t in gs.zones.graveyard            # sacrificed either way
        fetched = any(l.name == "Forest" for l in gs.zones.battlefield)
        assert fetched != expect_sneak, opp_life  # one mode or the other, never both


def test_core_engine_does_not_let_an_unblockable_attacker_be_blocked():
    from apl.match_apl import MatchAPL
    from engine import match_engine

    class Base(MatchAPL):
        def keep(self, hand, mulligans, on_play): return True
        def bottom(self, hand, n): return []
        def main_phase(self, gs): pass
        def main_phase_match(self, gs, opp): pass
        def declare_attackers(self, gs, opp): return []
        def declare_blockers(self, gs, opp, attackers): return {}

    class Sneak(Base):
        def main_phase_match(self, gs, opp):
            if not gs.zones.battlefield:
                bear, t = _creature("Bear", 2), _tunnel()
                gs.zones.battlefield += [bear, t]
                assert gs.escape_tunnel_unblockable(t, bear)
        def declare_attackers(self, gs, opp):
            return [c for c in gs.zones.battlefield if c.has(Tag.CREATURE)]

    class Wall(Base):
        def main_phase_match(self, gs, opp):
            if not gs.zones.battlefield:
                gs.zones.battlefield.append(_creature("Wall", 0, 4))
        def declare_blockers(self, gs, opp, attackers):
            wall = [c for c in gs.zones.battlefield if c.has(Tag.CREATURE)]
            return {id(a): list(wall) for a in attackers}

    seen = {}
    class Watch(Wall):
        def main_phase_match(self, gs, opp):
            super().main_phase_match(gs, opp)
            seen.setdefault("life", []).append(gs.life)

    deck = [Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest",
                 tags={Tag.LAND}) for _ in range(60)]
    # Wall is on the play so its blocker is out before the Bear attacks.
    match_engine.run_match(Watch(), list(deck), Sneak(), list(deck),
                           on_play=True, max_turns=3, seed=1)
    # Turn 2 (Sneak's first): unblockable, 2 damage lands. After that the
    # Bear is an ordinary 2/2 again and the Wall blocks it.
    assert seen["life"][:3] == [20, 18, 18], seen


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
