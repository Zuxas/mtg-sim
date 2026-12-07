"""#134: in a match the pilots choose attacks and blocks on the default
engine (engine/match_runner.py), and a creature tapped by an effect untaps
in its controller's untap step.

Before #134 the runner sent every eligible creature in and blocked
biggest-on-biggest, whatever the pilots' declare_attackers/declare_blockers
said, so no pilot's combat logic ran on the default engine.

Also: Stormchaser's Talent makes one Otter, not two (its Class ETB and its
ETB_EFFECTS handler both used to run).

Run: python tests/test_runner_pilot_combat.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.keywords import KWTag
from engine.match_runner import TwoPlayerGameState, _resolve_combat, _run_player_turn, MatchResult


def _bear(name="Bear", p="2", t="2"):
    c = Card(name=name, mana_cost="{1}{G}", cmc=2, type_line="Creature - Bear",
             oracle_text="", power=p, toughness=t, colors=["G"])
    c.tags.add(Tag.CREATURE)
    c.summoning_sickness = False
    return c


class _Pilot:
    def __init__(self, attack=True, block=True):
        self.attack, self.block = attack, block

    def declare_attackers(self, gs, opponent):
        return [c for c in gs.zones.battlefield if c.has(Tag.CREATURE)] if self.attack else []

    def declare_blockers(self, gs, opponent, attackers):
        if not self.block:
            return {}
        mine = [c for c in gs.zones.battlefield if c.has(Tag.CREATURE)]
        return {id(a): [b] for a, b in zip(attackers, mine)}


def _game(atk_pilot, def_pilot):
    gs = TwoPlayerGameState([], [])
    gs.turn = 3
    gs.apl_a, gs.apl_b = atk_pilot, def_pilot
    gs.bf_a = [_bear("Attacker")]
    gs.bf_b = [_bear("Blocker")]
    return gs


def test_a_pilot_that_declines_to_attack_does_not_attack():
    gs = _game(_Pilot(attack=False), _Pilot())
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 0 and not getattr(gs.bf_a[0], "tapped_from_attack", False)


def test_a_pilot_that_declines_to_block_takes_the_damage():
    gs = _game(_Pilot(), _Pilot(block=False))
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 2 and not atk_lost and not blk_lost


def test_a_pilot_block_is_honoured():
    gs = _game(_Pilot(), _Pilot())
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 0 and len(atk_lost) == 1 and len(blk_lost) == 1


def test_a_pilot_cannot_block_with_a_tapped_creature():
    gs = _game(_Pilot(), _Pilot())
    gs.bf_b[0].tapped_from_attack = True    # attacked last turn
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 2


def test_without_pilots_the_old_combat_is_kept():
    gs = _game(None, None)                  # goldfish path: no APLs
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 0 and atk_lost and blk_lost   # attacks and is blocked


class _Idle(_Pilot):
    """Takes its turn and does nothing."""
    def __init__(self):
        super().__init__(attack=False, block=False)

    def main_phase(self, gs):
        pass


def test_a_creature_tapped_by_an_effect_untaps_in_its_controllers_untap_step():
    gs = _game(_Idle(), _Idle())
    gs.bf_b = []                            # nothing can kill the bear
    gs.bf_a[0].tapped = True                # e.g. Eddymurk Crab's ETB
    gs.lib_a = [_bear() for _ in range(5)]
    with contextlib.redirect_stdout(io.StringIO()):
        _run_player_turn(gs, "a", gs.apl_a, skip_draw=False, result=MatchResult(), turn_num=3)
    assert not gs.bf_a[0].tapped


def _match_apl():
    from apl.match_apl import GenericMatchAPL   # MatchAPL's own combat hooks
    return GenericMatchAPL()


def test_the_default_attack_hook_sees_haste():
    gs = _game(_match_apl(), _match_apl())
    gs.bf_b = []
    gs.bf_a[0].summoning_sickness = True    # cast this turn...
    gs.bf_a[0].tags.add(KWTag.HASTE)        # ...with haste
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 2
    assert gs.bf_a[0].summoning_sickness    # the pilot's view is undone


def test_an_effect_tapped_creature_cannot_attack():
    gs = _game(_Pilot(), _Pilot())
    gs.bf_b = []
    gs.bf_a[0].tapped = True
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 0


def test_an_effect_tapped_creature_cannot_block():
    gs = _game(_Pilot(), _Pilot())
    gs.bf_b[0].tapped = True
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 2 and not blk_lost


def test_the_default_block_hook_skips_a_creature_that_attacked_last_turn():
    gs = _game(_Pilot(), _match_apl())   # always attacks
    big = _bear("Tapped Giant", "5", "5")
    big.tapped_from_attack = True           # attacked last turn, first in order
    gs.bf_b = [big, _bear("Ready Blocker", "3", "3")]
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 0 and len(atk_lost) == 1 and not blk_lost
    assert not big.tapped                   # the pilot's view is undone


def test_the_default_attack_hook_sees_the_race():
    # A has dealt 15 and B is at 5: the default hook pushes a 2/2 into a 5/5
    # only if it can read both damage totals.
    gs = _game(_match_apl(), _Pilot(block=False))
    gs.damage_to_b, gs.life_b = 15, 5
    gs.bf_b = [_bear("Wall", "5", "5")]
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 2


def test_a_blocker_tapped_in_window_one_cannot_block():
    import engine.match_runner as mr
    atk, dfn = _Pilot(), _Pilot()
    atk.WANTS_INSTANT_COMBAT = True
    gs = _game(atk, dfn)

    def window(gs, attacker, window):
        if window == 1:
            gs.bf_b[0].tapped = True        # e.g. a tap-down instant
    real, mr._run_combat_window_runner = mr._run_combat_window_runner, window
    try:
        dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    finally:
        mr._run_combat_window_runner = real
    assert dmg == 2 and not atk_lost and not blk_lost


def test_the_prowess_block_hook_skips_kaito_on_the_opponents_turn():
    from apl.izzet_prowess_standard_match import IzzetProwessStandardMatchAPL
    gs = _game(_Pilot(), IzzetProwessStandardMatchAPL())
    kaito = _bear("Kaito, Bane of Nightmares", "3", "4")
    kaito._creature_on_own_turn_only = True   # not a creature on A's turn
    wall = _bear("Wall", "2", "3")
    gs.bf_b = [kaito, wall]
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 0                          # the 2/3 blocks the 2/2
    assert not kaito.tapped                  # the pilot's view is undone


def test_the_prowess_block_hook_skips_an_impending_overlord():
    from apl.izzet_prowess_standard_match import IzzetProwessStandardMatchAPL
    gs = _game(_Pilot(), IzzetProwessStandardMatchAPL())
    overlord = _bear("Overlord of the Hauntwoods", "6", "5")
    overlord._impending_creature, overlord.time_counters = True, 4
    gs.bf_b = [overlord, _bear("Wall", "2", "3")]
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 0                          # the 2/3 blocks the 2/2
    assert not overlord.tapped


def test_the_default_attack_hook_ignores_kaito_on_the_opponents_turn():
    # No race pressure: the default hook holds a 2/2 back from a ready 3/4,
    # but Kaito cannot block on A's turn.
    gs = _game(_match_apl(), _Pilot(block=False))
    kaito = _bear("Kaito, Bane of Nightmares", "3", "4")
    kaito._creature_on_own_turn_only = True
    gs.bf_b = [kaito]
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 2
    assert not kaito.tapped


def test_the_block_hook_sees_life_lost_in_window_one():
    # B is at 6; a window-1 Bolt to face leaves 3 facing a 3/3. The default
    # hook chumps only if it reads the life total after the window.
    import engine.match_runner as mr
    atk = _Pilot()
    atk.WANTS_INSTANT_COMBAT = True
    gs = _game(atk, _match_apl())
    gs.bf_a = [_bear("Giant", "3", "3")]
    gs.bf_b = [_bear("Chump", "1", "1")]
    gs.life_b = 6

    def window(gs, attacker, window):
        if window == 1:
            gs.life_b -= 3
            gs.damage_to_b = getattr(gs, "damage_to_b", 0) + 3
    real, mr._run_combat_window_runner = mr._run_combat_window_runner, window
    try:
        dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    finally:
        mr._run_combat_window_runner = real
    assert dmg == 0 and len(blk_lost) == 1


def _talent():
    return Card(name="Stormchaser's Talent", mana_cost="{U}", cmc=1,
                type_line="Enchantment - Class", colors=["U"])


def test_the_prowess_block_hook_does_not_name_a_talent():
    # Prowess at 3 faces a 3/3 with an untapped Talent first and a 1/1
    # second. AwareMatchAPL used to nominate the Talent (dropped by the
    # runner) and take lethal-range 3.
    from apl.izzet_prowess_standard_match import IzzetProwessStandardMatchAPL
    gs = _game(_Pilot(), IzzetProwessStandardMatchAPL())
    gs.bf_a = [_bear("Giant", "3", "3")]
    talent = _talent()
    gs.bf_b = [talent, _bear("Chump", "1", "1")]
    gs.life_b = 3
    dmg, atk_lost, blk_lost, *_ = _resolve_combat(gs, "a")
    assert dmg == 0 and len(blk_lost) == 1
    assert talent in gs.bf_b and not talent.tapped


def test_the_prowess_attack_hook_treats_a_talent_board_as_open():
    # B represents a counter and has only a Talent. With no blockers the hook
    # sends everything; reading the Talent as a blocker used to route into
    # the counter hold-back and keep the 3-drop home.
    from apl.izzet_prowess_standard_match import IzzetProwessStandardMatchAPL
    pilot = IzzetProwessStandardMatchAPL()
    pilot._opp_likely_has_counter = lambda: True
    gs = _game(pilot, _Pilot(block=False))
    big = _bear("Giant", "3", "3")
    big.cmc = 3
    gs.bf_a = [_bear("Bear"), big]
    gs.bf_b = [_talent()]
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 5


def test_stormchasers_talent_makes_one_otter():
    from engine.game_state import GameState
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
        talent = Card(name="Stormchaser's Talent", mana_cost="{U}", cmc=1,
                      type_line="Enchantment - Class", colors=["U"])
        gs.zones.battlefield.append(talent)
        gs._apply_entering_etb(talent)
    otters = [c for c in gs.zones.battlefield if c.name == "Otter Token"]
    assert len(otters) == 1, [c.name for c in gs.zones.battlefield]
    assert talent.counters == 1


def _boros_turn(name, defender=None, life_b=20, result=None):
    """One full runner turn: the real Boros Energy pilot attacks with one
    `name` from the real deck list (into an empty board by default)."""
    import copy
    from data.deck import load_deck_from_file
    from apl.boros_energy_match import BorosEnergyMatchAPL
    deck, _ = load_deck_from_file(os.path.join(ROOT, "decks", "boros_energy_modern.txt"))
    card = copy.copy(next(c for c in deck if c.name == name))
    card.summoning_sickness = False
    gs = TwoPlayerGameState([], [])
    gs.turn = 3
    gs.life_b = life_b
    gs.apl_a, gs.apl_b = BorosEnergyMatchAPL(), _Idle()
    gs.bf_a, gs.bf_b = [card], list(defender or [])
    if defender:
        gs.apl_b.block = True
    with contextlib.redirect_stdout(io.StringIO()):
        _run_player_turn(gs, "a", gs.apl_a, skip_draw=True,
                         result=result or MatchResult(), turn_num=3)
    return gs


def test_mobilize_warriors_attack_on_the_runner():
    # Voice of Victory 1/3 + two 1/1 Warriors that enter tapped and attacking.
    gs = _boros_turn("Voice of Victory")
    assert gs.life_b == 17 and gs.damage_to_b == 3, (gs.life_b, gs.damage_to_b)
    assert not [c for c in gs.bf_a if c.name == "Warrior Token"]   # sacrificed at end step


def test_phlage_attack_trigger_reaches_the_runner_once():
    # 6/6 Phlage: attack trigger 3 to face + 3 life, then 6 combat damage.
    gs = _boros_turn("Phlage, Titan of Fire's Fury")
    assert (gs.life_a, gs.life_b, gs.damage_to_b) == (23, 11, 9), \
        (gs.life_a, gs.life_b, gs.damage_to_b)


def test_a_lethal_attack_trigger_ends_the_game_before_blocks():
    # Phlage's 3 to face kills a defender at 3. The 4/4 first-strike lifelink
    # blocker must not get to block and gain the defender back to 4.
    wall = _bear("Wall", "4", "4")
    wall.tags.update({KWTag.FIRST_STRIKE, KWTag.LIFELINK})
    result = MatchResult()
    gs = _boros_turn("Phlage, Titan of Fire's Fury", defender=[wall], life_b=3, result=result)
    assert gs.life_b <= 0 and gs.damage_to_b == 3, (gs.life_b, gs.damage_to_b)
    assert wall in gs.bf_b
    assert result.won and result.kill_turn == 3, (result.won, result.kill_turn)


def test_a_hook_cannot_add_a_creature_that_was_already_tapped():
    # Only creatures that ENTER attacking skip the declaration checks.
    class Cheat(_Pilot):
        def declare_attackers(self, gs, opponent):
            return list(gs.zones.battlefield)
    gs = _game(Cheat(), _Pilot(block=False))
    gs.bf_b = []
    gs.bf_a[0].tapped = True
    dmg, *_ = _resolve_combat(gs, "a")
    assert dmg == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS:", name)
