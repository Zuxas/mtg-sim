"""Only creatures attack and block in match_runner combat.

Every nonland permanent used to be an attacker and a blocker, and a missing
power counts as 2, so an Amulet of Vigor hit for 2 a turn.

Run: python tests/test_noncreatures_do_not_fight.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.match_runner import TwoPlayerGameState, _can_fight, _resolve_combat


def _card(name, type_line, power=None, toughness=None, tags=()):
    c = Card(name=name, mana_cost="", cmc=0, type_line=type_line,
             power=power, toughness=toughness)
    c.tags = set(tags)
    return c


def _gs(bf_a, bf_b):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = TwoPlayerGameState([], [])
    gs.bf_a, gs.bf_b = list(bf_a), list(bf_b)
    return gs


def test_predicate():
    assert _can_fight(_card("Bear", "Creature - Bear", "2", "2", {Tag.CREATURE}))
    assert _can_fight(_card("Bear", "Creature - Bear", "2", "2"))          # untagged
    assert _can_fight(_card("Wagon", "Artifact - Vehicle", "4", "4"))      # see ponytail note
    assert not _can_fight(_card("Amulet of Vigor", "Artifact"))
    assert not _can_fight(_card("Seam Rip", "Enchantment"))
    assert not _can_fight(_card("Clue Token", "Token Artifact - Clue", "0", "0"))
    # an Overlord cast for its impending cost is an enchantment until the counters are gone
    overlord = _card("Overlord of the Balemurk", "Enchantment Creature - Avatar Horror", "5", "5")
    overlord._impending_creature, overlord.time_counters = True, 5
    assert not _can_fight(overlord)
    overlord.time_counters = 0                     # last counter removed
    assert _can_fight(overlord)
    # time counters alone do not stop a creature (vanishing, suspend)
    vanisher = _card("Keldon Marauders", "Creature - Human Warrior", "3", "3", {Tag.CREATURE})
    vanisher.time_counters = 2
    assert _can_fight(vanisher)


def test_artifact_does_not_attack():
    gs = _gs([_card("Amulet of Vigor", "Artifact")], [])
    assert _resolve_combat(gs, "a")[0] == 0


def test_enchantment_does_not_block():
    bear = _card("Bear", "Creature - Bear", "2", "2", {Tag.CREATURE})
    gs = _gs([bear], [_card("Seam Rip", "Enchantment")])
    dmg, a_lost, b_lost = _resolve_combat(gs, "a")[:3]
    assert dmg == 2 and not a_lost and not b_lost, (dmg, a_lost, b_lost)


if __name__ == "__main__":
    test_predicate()
    test_artifact_does_not_attack()
    test_enchantment_does_not_block()
    print("test_noncreatures_do_not_fight: OK")
