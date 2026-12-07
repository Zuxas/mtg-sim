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


def _run_fair(pilots, guides):
    """run_matchup._run_fair end to end with its loaders stubbed: decks are
    _main()/_side(), `pilots` maps deck name -> pilot, `guides` maps
    (deck, opp) -> guide plan. Returns (result, decks per game, guide calls)."""
    import apl, generate_matchup_data, run_matchup
    seen, calls = [], []
    saved = (generate_matchup_data.load_deck_and_apl, sideboard.get_sb_plan,
             apl.get_match_apl, bo3_match.run_match, apl.MATCH_APL_REGISTRY)
    generate_matchup_data.load_deck_and_apl = lambda name, fmt: (_main(), _side(), None)
    look = guides if callable(guides) else lambda d, o: guides.get((d, o), ([], []))
    sideboard.get_sb_plan = lambda d, o: (calls.append((d, o)), look(d, o))[1]
    apl.get_match_apl = lambda name: pilots[name]
    apl.MATCH_APL_REGISTRY = {apl._normalize_key(k): None for k in pilots}
    bo3_match.run_match = lambda a, da, b, db, **k: (seen.append((da, db)), _Game("a" if len(seen) % 2 else "b"))[1]
    sideboard._WARNED.clear()
    result = {}
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run_matchup._run_fair(result, "Ours", "Theirs", "standard", n=1, seed=1)
    finally:
        (generate_matchup_data.load_deck_and_apl, sideboard.get_sb_plan,
         apl.get_match_apl, bo3_match.run_match, apl.MATCH_APL_REGISTRY) = saved
    return result, seen, calls


def test_run_matchup_boards_both_sides_from_their_pilots():
    """_run_fair used to pass ([], []) for the deck under test when no guide
    plan was found, which run_bo3 reads as "do not board", and it read both
    guides before asking either pilot."""
    opp = Pilot()
    opp.ARCHETYPE = "aggro"            # so our Pilot uses its aggro plan
    result, seen, calls = _run_fair({"Ours": Pilot(), "Theirs": opp}, {})
    g2_ours, g2_theirs = seen[1]
    assert _n(g2_ours, "Abrade") == 2 and _n(g2_ours, "Opt") == 2 and len(g2_ours) == 60
    # theirs: control plan vs our control pilot, written one entry per copy
    assert _n(g2_theirs, "Negate") == 3 and _n(g2_theirs, "Shock") == 1 and len(g2_theirs) == 60
    assert result["sb_moves"] == (2, 3) and result["sb_skipped"] == (0, 0)
    assert result["our_sb"] and result["opp_sb"] and result["sb_mode"] == "real"
    assert calls == [], "both pilots have plans: no guide lookup"


def test_run_matchup_falls_back_to_the_guide_for_a_pilot_without_a_plan():
    guides = {("Theirs", "Ours"): (["1 Negate"], ["1 Shock"])}
    result, seen, calls = _run_fair({"Ours": Pilot(), "Theirs": Aggro()}, guides)
    g2_theirs = seen[1][1]
    assert _n(g2_theirs, "Negate") == 1 and _n(g2_theirs, "Shock") == 3
    assert calls == [("Theirs", "Ours")]
    # neither pilot nor guide has a plan: that side plays its game-1 deck
    result, seen, calls = _run_fair({"Ours": Pilot(), "Theirs": Aggro()}, {})
    assert seen[1][1] is seen[0][1] and result["sb_moves"] == (2, 0) and not result["opp_sb"]


def test_a_strict_guide_failure_is_not_turned_into_a_heuristic_result():
    """The guide is read lazily, but a strict (SIM_DEBUG) failure must still
    reach the job error handler, not the broad Bo3 -> heuristic fallback."""
    def missing(d, o): raise FileNotFoundError("no playbook folders")
    try:
        _run_fair({"Ours": Pilot(), "Theirs": Aggro()}, missing)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("guide failure was swallowed")
    # both pilots have plans: the broken guide folder is never touched
    opp = Pilot()
    opp.ARCHETYPE = "aggro"
    result, _, calls = _run_fair({"Ours": Pilot(), "Theirs": opp}, missing)
    assert calls == [] and result["sb_mode"] == "real"


def test_gauntlet_summary_flags_one_sided_zero_and_missing_bo3():
    from parallel_launcher import sb_summary
    real = lambda moves, skipped=(0, 0), ours=True, opp=True: {
        "sb_mode": "real", "sb_moves": moves, "sb_skipped": skipped, "our_sb": ours, "opp_sb": opp}
    # three plans for us, one for them; one of ours applied zero cards
    line = sb_summary([real((6, 4)), real((3, 0), (0, 2), opp=False), real((0, 0), opp=False)])
    assert "3 Bo3 pairings" in line and "with a plan 3/1 (ours/theirs)" in line
    assert "cards in 9/4" in line
    assert "2 plan moves skipped" in line and "1 one-sided" in line and "[!SB-PARTIAL]" in line
    assert "[!SB-NONE]" not in line and "[!SB-NO-BO3]" not in line
    line = sb_summary([real((0, 0), ours=False, opp=False)])
    assert "with a plan 0/0" in line and "[!SB-NONE]" in line
    line = sb_summary([{"sb_mode": "heuristic"}, {"type": "combo"}, {"error": "x"}])
    assert "0 Bo3 pairings" in line and "2 without a real Bo3" in line
    assert "[!SB-NONE]" in line and "[!SB-NO-BO3]" in line
    assert line.isascii()


def test_a_dict_sideboard_brings_real_cards_in():
    """run_matchup and bo3_gauntlet pass the sideboard as {name: qty}. Cards
    were built by a helper that imported a function that does not exist, so
    nothing ever came in (needs data/rules_reference, like test_sb_plans)."""
    sideboard._WARNED.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        deck, skipped = apply_sideboard_plan_counted(_main(), {"Negate": 2}, ["2 Negate"], ["2 Opt"])
    neg = [c for c in deck if c.name == "Negate"]
    assert len(neg) == 2 and skipped == 0 and len(deck) == 60
    assert neg[0] is not neg[1] and "Counter target noncreature spell" in neg[0].oracle_text


def test_a_failed_card_lookup_is_retried_not_cached():
    import data.deck
    real = data.deck._get_cards_local
    sideboard._sb_card_template.cache_clear()
    sideboard._WARNED.clear()
    def down(names): raise OSError("oracle file unavailable")
    data.deck._get_cards_local = down
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            assert sideboard._make_sb_card("Negate") is None
    finally:
        data.deck._get_cards_local = real
    card = sideboard._make_sb_card("Negate")
    assert card is not None and card.name == "Negate"
    assert sideboard._make_sb_card("Negate") is not card      # a fresh copy each time


def test_an_empty_card_lookup_is_retried_and_reported():
    """A lookup that returns no data must not cache a blank card, with or
    without MTG_SIM_ALLOW_UNRESOLVED, and must say so."""
    import data.deck
    real = data.deck._get_cards_local
    saved_env = os.environ.pop("MTG_SIM_ALLOW_UNRESOLVED", None)
    try:
        for allow in (False, True):
            sideboard._sb_card_template.cache_clear()
            sideboard._WARNED.clear()
            if allow:
                os.environ["MTG_SIM_ALLOW_UNRESOLVED"] = "1"
            data.deck._get_cards_local = lambda names: {}
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    got = sideboard._make_sb_card("Negate")
            finally:
                data.deck._get_cards_local = real
            if allow:
                assert got is not None and not got.oracle_text and "UNRESOLVED" in out.getvalue()
            else:
                assert got is None and "Negate" in out.getvalue()
            card = sideboard._make_sb_card("Negate")
            assert "Counter target noncreature spell" in card.oracle_text
    finally:
        os.environ.pop("MTG_SIM_ALLOW_UNRESOLVED", None)
        if saved_env is not None:
            os.environ["MTG_SIM_ALLOW_UNRESOLVED"] = saved_env


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
