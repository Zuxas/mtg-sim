"""Izzet Affinity pilot: blocking.

1. A creature that arrived this turn can block. The pilot only blocked with creatures that
   were not summoning sick.
2. A Drone token does not block a ground creature (oracle, Pinnacle Emissary: 'This token
   can block only creatures with flying').
3. It does not attack with everything: a small creature stays home from a bigger blocker,
   so it is untapped on the opponent's turn.

Run: python tests/test_affinity_blocks.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import affinity_match as m                 # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402


def _cards(path, *names):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(path)
    return [next(c for c in main if c.name == n) for n in names]


def _pair():
    return GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)


def _blockers(blocks):
    return [b for bs in (blocks or {}).values() for b in bs]


def test_new_creature_blocks_and_drone_stays_out():
    (ravager,) = _cards("decks/izzet_affinity_modern.txt", "Arcbound Ravager")
    (attacker,) = _cards("decks/boros_energy_modern.txt", "Guide of Souls")
    me, opp = _pair()
    with contextlib.redirect_stdout(io.StringIO()):
        me._make_token("Drone Token", 1, 1, "Token Artifact Creature - Drone")
    ravager.summoning_sickness = True
    me.zones.battlefield.append(ravager)
    opp.zones.battlefield.append(attacker)
    me.life = 1                                     # any unblocked damage is lethal
    with contextlib.redirect_stdout(io.StringIO()):
        blocks = m.IzzetAffinityMatchAPL().declare_blockers(me, opp, [attacker])
    used = _blockers(blocks)
    assert ravager in used, "a creature that arrived this turn can block"
    assert all(b.name != "Drone Token" for b in used), "a Drone blocks only flyers"


def test_small_creature_stays_home():
    (emry,) = _cards("decks/izzet_affinity_modern.txt", "Emry, Lurker of the Loch")
    (wall,) = _cards("decks/esper_blink_modern.txt", "Overlord of the Balemurk")
    me, opp = _pair()
    emry.summoning_sickness = False
    me.zones.battlefield.append(emry)
    opp.zones.battlefield.append(wall)
    with contextlib.redirect_stdout(io.StringIO()):
        attackers = m.IzzetAffinityMatchAPL().declare_attackers(me, opp)
    assert emry not in attackers, "a 1/2 does not attack into a 5/5"


if __name__ == "__main__":
    test_new_creature_blocks_and_drone_stays_out()
    test_small_creature_stays_home()
    print("ok")
