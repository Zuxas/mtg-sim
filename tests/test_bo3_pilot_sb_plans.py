"""run_bo3 sideboards from the pilots' own plans (#128, docs/sb-plans-in-bo3-spec.md).

Before: run_bo3 only sideboarded when the caller passed a plan, and a plan
side written one entry per copy (["Negate", "Negate"]) was dropped by the
parser, so games 2 and 3 were mostly played with the game-1 list.

Run: python tests/test_bo3_pilot_sb_plans.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card
from apl.match_apl import MatchAPL
from engine import bo3_match, sideboard
from engine.sideboard import plan_lines, apply_sideboard_plan_counted


def _card(name, type_line="Instant"):
    return Card(name=name, mana_cost="{1}", cmc=1, type_line=type_line, oracle_text="", colors=[])


def _main():
    return ([_card("Shock") for _ in range(4)] + [_card("Opt") for _ in range(4)]
            + [_card("Island", "Basic Land - Island") for _ in range(52)])


def _side():
    return [_card("Negate") for _ in range(3)] + [_card("Abrade") for _ in range(2)]


class Pilot(MatchAPL):
    name = "Test Pilot"
    ARCHETYPE = "control"
    SB_PLANS = {
        "aggro": (["2 Abrade"], ["2 Opt"]),
        "control": (["Negate", "Negate", "Negate"], ["Shock", "Shock", "Shock"]),   # one per copy
        "combo": (["2 Negate", "2 Duress"], ["4 Shock"]),                           # Duress is not in the 75
    }
    MATCHUP_SB_PLANS = {"rival": (["1 Negate"], ["1 Opt"])}

    def keep(self, hand, mulligans, on_play): return True
    def bottom(self, hand, n): return []
    def main_phase(self, gs): pass


class Aggro(Pilot):
    ARCHETYPE = "aggro"
    SB_PLANS = {}
    MATCHUP_SB_PLANS = {}


class _Game:
    def __init__(self, winner): self.winner, self.turn_count, self.win_method = winner, 5, "damage"


def _bo3(apl_a, apl_b, **kw):
    """run_bo3 with run_match replaced: records the decks each game was played with."""
    seen = []
    real = bo3_match.run_match
    bo3_match.run_match = lambda a, da, b, db, **k: (seen.append((da, db)), _Game("a" if len(seen) % 2 else "b"))[1]
    sideboard._WARNED.clear()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            result = bo3_match.run_bo3(apl_a, _main(), _side(), apl_b, _main(), _side(), seed=1, **kw)
    finally:
        bo3_match.run_match = real
    return result, seen


def _n(deck, name):
    return sum(c.name == name for c in deck)


def test_plan_lines_reads_both_shapes():
    assert plan_lines(["2 Negate", "1 Abrade"]) == ["2 Negate", "1 Abrade"]
    assert plan_lines(["Negate", "Negate", "Abrade"]) == ["2 Negate", "1 Abrade"]
    assert plan_lines(["2 Negate", "Abrade", "Abrade"]) == ["2 Negate", "2 Abrade"]
    assert plan_lines([]) == [] and plan_lines(None) == []


def test_sb_plan_for_takes_a_pilot_or_an_archetype():
    p = Pilot()
    assert p.sb_plan_for("aggro") == (["2 Abrade"], ["2 Opt"])
    assert p.sb_plan_for(Aggro()) == (["2 Abrade"], ["2 Opt"])
    assert p.sb_plan_for("ramp") is None


def test_named_matchup_plan_beats_the_archetype_plan():
    opp = Aggro()
    opp.registry_key = "rival"
    assert Pilot().sb_plan_for(opp) == (["1 Negate"], ["1 Opt"])
    opp.registry_key = "someone-else"
    assert Pilot().sb_plan_for(opp) == (["2 Abrade"], ["2 Opt"])


def test_run_bo3_uses_the_pilots_plans_when_none_is_passed():
    result, seen = _bo3(Pilot(), Aggro())
    g1_a, _ = seen[0]
    g2_a, g2_b = seen[1]
    assert _n(g1_a, "Abrade") == 0, "game 1 is pre-board"
    assert _n(g2_a, "Abrade") == 2 and _n(g2_a, "Opt") == 2 and len(g2_a) == 60
    assert _n(g2_b, "Abrade") == 0, "the aggro pilot has no plan"
    assert (result.sb_moves_a, result.sb_skipped_a, result.sb_moves_b) == (2, 0, 0)


def test_a_plan_written_one_entry_per_copy_is_applied():
    _, seen = _bo3(Pilot(), Pilot())               # control vs control
    g2_a, g2_b = seen[1]
    for deck in (g2_a, g2_b):
        assert _n(deck, "Negate") == 3 and _n(deck, "Shock") == 1 and len(deck) == 60


def test_an_explicit_plan_wins_and_an_empty_one_disables():
    _, seen = _bo3(Pilot(), Aggro(), sb_plan_a=(["1 Negate"], ["1 Shock"]))
    assert _n(seen[1][0], "Negate") == 1 and _n(seen[1][0], "Abrade") == 0
    result, seen = _bo3(Pilot(), Aggro(), sb_plan_a=())
    assert _n(seen[1][0], "Abrade") == 0 and result.sb_moves_a == 0


def test_moves_that_cannot_be_made_are_counted_and_the_deck_stays_60():
    class Combo(Aggro):
        ARCHETYPE = "combo"
    result, seen = _bo3(Pilot(), Combo())
    deck = seen[1][0]
    assert len(deck) == 60 and _n(deck, "Negate") == 2
    # asked: 4 in (2 Duress missing), 4 out; made: 2 in, 2 out
    assert (result.sb_moves_a, result.sb_skipped_a) == (2, 4)


def test_counted_apply_reports_unreadable_entries():
    sideboard._WARNED.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        deck, skipped = apply_sideboard_plan_counted(_main(), _side(), ["2 Negate", "??"], ["2 Shock"])
    assert _n(deck, "Negate") == 2 and skipped == 1


def test_get_match_apl_sets_the_registry_key():
    from apl import get_match_apl
    with contextlib.redirect_stdout(io.StringIO()):
        apl = get_match_apl("izzetprowessstandard")
    assert apl.registry_key == "izzetprowessstandard"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
