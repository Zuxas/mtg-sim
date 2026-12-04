"""The core match engine (engine.match_engine, used by Bo3) runs the same
start-of-turn and end-of-turn steps as the goldfish and the match runner.

It had no upkeep step, no end step and no cleanup step: Sagas never advanced,
Aether Vial never ticked, "until end of turn" pumps and animated lands lasted
the whole game, tokens to be sacrificed at end of turn stayed, impending never
counted down, revolt never switched off, conditional keywords were never
evaluated, and Treasures gave no mana.

Run: python tests/test_core_turn_structure.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from apl.match_apl import MatchAPL
from engine import match_engine
from engine.keywords import KWTag


def _card(name, type_line="Creature", power="2", toughness="2", text="", tags=(Tag.CREATURE,)):
    c = Card(name=name, mana_cost="", cmc=0, type_line=type_line, oracle_text=text,
             power=power, toughness=toughness)
    c.tags = set(tags)
    return c


def _land():
    c = Card(name="Island", mana_cost="", cmc=0, type_line="Basic Land — Island")
    c.tags = {Tag.LAND}
    return c


class Idle(MatchAPL):
    name = "Idle"
    def keep(self, hand, mulligans, on_play): return True
    def bottom(self, hand, n): return []
    def main_phase(self, gs): pass
    def main_phase_match(self, gs, opp): pass
    def declare_attackers(self, gs, opp): return []
    def declare_blockers(self, gs, opp, attackers): return {}


class Planter(Idle):
    """Puts `plant()` cards onto its battlefield in its first main phase and
    records what `look(gs)` sees at the start of each later main phase."""
    def __init__(self, plant, look):
        self.plant, self.look, self.seen, self.planted = plant, look, [], None

    def main_phase_match(self, gs, opp):
        if self.planted is None:
            self.planted = self.plant(gs)
            gs.zones.battlefield.extend(self.planted)
        else:
            self.seen.append(self.look(gs, self.planted))


def _play(plant, look, turns=3):
    apl = Planter(plant, look)
    deck = [_land() for _ in range(40)]
    with contextlib.redirect_stdout(io.StringIO()):
        match_engine.run_match(apl, deck, Idle(), list(deck), on_play=True, max_turns=turns, seed=1)
    return apl


def test_until_end_of_turn_pump_wears_off():
    def plant(gs):
        c = _card("Bear")
        c.counters, c._pump_until_eot = 3, 3
        return [c]
    apl = _play(plant, lambda gs, p: (p[0].counters, p[0]._pump_until_eot))
    assert apl.seen[0] == (0, 0), apl.seen


def test_end_of_turn_sacrifice_and_impending():
    def plant(gs):
        token = _card("Warrior Token")
        token._sacrifice_at_eot = True
        overlord = _card("Overlord of the Balemurk", "Enchantment Creature - Avatar Horror", "5", "5", tags=())
        overlord._impending_creature, overlord.time_counters = True, 2
        return [token, overlord]
    apl = _play(plant, lambda gs, p: (p[0] in gs.zones.battlefield, p[1].time_counters))
    assert apl.seen[0] == (False, 1) and apl.seen[1] == (False, 0), apl.seen


def test_upkeep_ticks_aether_vial():
    def plant(gs):
        return [_card("Aether Vial", "Artifact", None, None, tags=())]
    apl = _play(plant, lambda gs, p: p[0].counters)
    assert apl.seen == [1, 2], apl.seen


def test_revolt_ends_with_the_turn():
    def plant(gs):
        gs.permanent_left()
        assert gs.revolt_active()
        return []
    apl = _play(plant, lambda gs, p: gs.revolt_active())
    assert apl.seen[0] is False, apl.seen


def test_conditional_keyword_is_evaluated():
    text = "This creature has haste as long as an opponent has 10 or less life."
    def plant(gs):
        gs._match_opp.life = 9
        return [_card("Bloodghast", text=text)]
    apl = _play(plant, lambda gs, p: KWTag.HASTE in p[0].tags)
    assert apl.seen[0] is True, apl.seen


def test_treasure_is_mana_and_is_sacrificed_when_spent():
    def plant(gs):
        return [_card("Treasure Token", "Token Artifact — Treasure", None, None, tags=())
                for _ in range(2)]
    def look(gs, p):
        before = gs.mana_pool.total()
        paid = gs.pay_mana("{R}", 1)                 # no red source but a Treasure
        return (before, paid, sum(1 for c in gs.zones.battlefield if c.name == "Treasure Token"))
    apl = _play(plant, look, turns=2)
    lands, paid, left = apl.seen[0]
    assert paid and left == 1 and lands == 2, apl.seen   # two Treasures, no lands played


def test_upkeep_comes_before_the_draw():
    # Delver counts instants and sorceries in library + graveyard at upkeep.
    # With exactly six, all in the library and one on top, it flips only if
    # the check runs before that card is drawn.
    spell = lambda: Card(name="Opt", mana_cost="{U}", cmc=1, type_line="Instant")
    class DelverPilot(Idle):
        seen = None
        def main_phase_match(self, gs, opp):
            if gs.turn == 1:
                d = _card("Delver of Secrets", "Creature \u2014 Human Wizard", "1", "1")
                gs.zones.battlefield.append(d)
                self.delver = d
                lands = [c for c in gs.zones.library if c.is_land()]
                gs.zones.library[:] = [spell() for _ in range(6)] + lands
            elif gs.turn == 2:
                self.seen = getattr(self.delver, "_flipped", False)
    apl = DelverPilot()
    deck = [_land() for _ in range(40)]
    with contextlib.redirect_stdout(io.StringIO()):
        match_engine.run_match(apl, deck, Idle(), list(deck), on_play=True, max_turns=2, seed=1)
    assert apl.seen is True


def test_a_combat_death_sets_revolt_for_its_controller_only():
    seen = {}
    class Attacker(Idle):
        def main_phase_match(self, gs, opp):
            if gs.turn == 2 and not gs.zones.battlefield:
                c = _card("Goblin", power="1", toughness="1")
                c.summoning_sickness = False
                gs.zones.battlefield.append(c)
        def declare_attackers(self, gs, opp):
            return [c for c in gs.zones.battlefield if c.name == "Goblin"]
        def main_phase2(self, gs):
            if gs.turn == 2:
                seen["attacker"] = gs.revolt_active()
                seen["defender"] = gs._match_opp.revolt_active()
    class Blocker(Idle):
        def main_phase_match(self, gs, opp):
            if not gs.zones.battlefield:
                gs.zones.battlefield.append(_card("Wall", power="2", toughness="4"))
        def declare_blockers(self, gs, opp, attackers):
            wall = next(c for c in gs.zones.battlefield if c.name == "Wall")
            return {id(a): [wall] for a in attackers} if attackers else {}
    deck = [_land() for _ in range(40)]
    with contextlib.redirect_stdout(io.StringIO()):
        match_engine.run_match(Attacker(), deck, Blocker(), list(deck), on_play=True, max_turns=2, seed=1)
    assert seen == {"attacker": True, "defender": False}, seen


def _curiosity_game(block_one, curiosities=1, powers=("1", "1")):
    seen = {}
    class Attacker(Idle):
        def main_phase_match(self, gs, opp):
            if gs.turn == 2 and not any(c.name == "Goblin" for c in gs.zones.battlefield):
                for power in powers:
                    c = _card("Goblin", power=power, toughness="1")
                    c.summoning_sickness = False
                    gs.zones.battlefield.append(c)
                for _ in range(curiosities):
                    gs.zones.battlefield.append(
                        _card("Enduring Curiosity", "Enchantment", None, None, tags=()))
                seen["before"] = len(gs.zones.hand)
        def declare_attackers(self, gs, opp):
            return [c for c in gs.zones.battlefield if c.name == "Goblin"]
        def main_phase2(self, gs):
            if gs.turn == 2:
                seen["after"] = len(gs.zones.hand)
    class Blocker(Idle):
        def main_phase_match(self, gs, opp):
            if not any(c.name == "Wall" for c in gs.zones.battlefield):
                gs.zones.battlefield.append(_card("Wall", power="0", toughness="4"))
        def declare_blockers(self, gs, opp, attackers):
            wall = next(c for c in gs.zones.battlefield if c.name == "Wall")
            return {id(attackers[0]): [wall]} if attackers and block_one else {}
    deck = [_land() for _ in range(40)]
    with contextlib.redirect_stdout(io.StringIO()):
        match_engine.run_match(Attacker(), deck, Blocker(), list(deck), on_play=True, max_turns=2, seed=1)
    return seen["after"] - seen["before"]


def test_enduring_curiosity_draws_one_per_unblocked_attacker():
    """The runner has drawn for Enduring Curiosity since May; the core did not."""
    assert _curiosity_game(block_one=False) == 2
    assert _curiosity_game(block_one=True) == 1
    assert _curiosity_game(block_one=False, curiosities=2) == 4      # each one triggers
    assert _curiosity_game(block_one=False, powers=("1", "0")) == 1  # 0 power deals no damage


def test_only_creatures_attack_and_block():
    # A pilot that returns every permanent, and one that blocks with every
    # permanent: the engine keeps the creatures and drops the rest.
    fought = {}
    real = match_engine.resolve_combat
    def spy(attackers, blocks, active, mgs):
        fought["attackers"] = [a.name for a in attackers]
        fought["blockers"] = [b.name for bl in blocks.values() for b in bl]
        return real(attackers, blocks, active, mgs)
    class Everything(Idle):
        def main_phase_match(self, gs, opp):
            if not gs.zones.battlefield:
                bear = _card("Bear")
                bear.summoning_sickness = False
                gs.zones.battlefield += [bear, _card("Seam Rip", "Enchantment", None, None, tags=())]
        def declare_attackers(self, gs, opp):
            return list(gs.zones.battlefield)
    class BlocksWithAll(Idle):
        def main_phase_match(self, gs, opp):
            if not gs.zones.battlefield:
                gs.zones.battlefield += [_card("Wall", power="0", toughness="4"),
                                         _card("Roiling Vortex", "Enchantment", None, None, tags=())]
        def declare_blockers(self, gs, opp, attackers):
            return {id(a): list(gs.zones.battlefield) for a in attackers}
    deck = [_land() for _ in range(40)]
    match_engine.resolve_combat = spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            match_engine.run_match(Everything(), deck, BlocksWithAll(), list(deck),
                                   on_play=False, max_turns=1, seed=1)
    finally:
        match_engine.resolve_combat = real
    assert fought == {"attackers": ["Bear"], "blockers": ["Wall"]}, fought


def test_default_pilot_does_not_send_noncreatures():
    from engine.game_state import GameState
    with contextlib.redirect_stdout(io.StringIO()):
        gs, opp = GameState([]), GameState([])
    bear = _card("Bear")
    bear.summoning_sickness = False
    gs.zones.battlefield = [bear, _card("Seam Rip", "Enchantment", None, None, tags=())]
    class Default(MatchAPL):
        name = "d"
        def keep(self, hand, mulligans, on_play): return True
        def bottom(self, hand, n): return []
        def main_phase(self, gs): pass
    assert [c.name for c in Default().declare_attackers(gs, opp)] == ["Bear"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok", name)
            except AssertionError as e:
                print("FAIL", name, e)
                failed = True
    if globals().get("failed"):
        sys.exit(1)
