"""scripts/pilot_faults.py: the audit runs, counts turns, and reports the kinds of fault it
is meant to find.

Run: python tests/test_pilot_faults_script.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.chdir(ROOT)

import pilot_faults as pf                            # noqa: E402


class _Card:
    def __init__(self, type_line, cost, text=""):
        self.type_line, self.mana_cost, self.oracle_text = type_line, cost, text


def test_what_counts_as_idle():
    assert pf._sorcery_speed(_Card("Creature - Beast", "{2}{G}"))
    assert not pf._sorcery_speed(_Card("Instant", "{U}{U}"))
    assert not pf._sorcery_speed(_Card("Creature - Faerie", "{1}{U}", "Flash\nFlying"))
    assert not pf._sorcery_speed(_Card("Sorcery", ""))            # no cost: cannot be cast
    assert not pf._sorcery_speed(_Card("Sorcery", "{X}{G}"))


def test_removal_is_set_apart():
    assert pf.needs_opponent(_Card("Instant", "{B}", "Destroy target creature if it has mana value 2 or less."))
    assert pf.needs_opponent(_Card("Instant", "{U}{U}", "Counter target spell."))
    assert not pf.needs_opponent(_Card("Creature", "{G}", "When this creature enters, you may put a land card from your hand onto the battlefield tapped."))


def test_an_audit_runs_and_counts():
    with contextlib.redirect_stdout(io.StringIO()):
        job = next(d for d in pf.decks() if d[0] == "amulettitan") + (8,)
        r = pf.audit(job)
    assert "error" not in r, r.get("error")
    assert r["games"] == 8 and r["turns"] > 20 and r["hand_turns"]
    f = pf.findings(dict(r, hand_turns=dict(r["hand_turns"]), drawn_games=dict(r["drawn_games"])))
    assert all(isinstance(s, int) and isinstance(t, str) for s, t in f)


def test_findings_thresholds():
    r = {"hand_turns": {"Idle Card": 20, "Fine Card": 20}, "idle_turns": {"Idle Card": 10, "Fine Card": 2},
         "drawn_games": {"Stuck Card": 10}, "never_cast_games": {"Stuck Card": 8},
         "land_turns": 40, "land_skipped": 10, "missed_lethal": 1, "reactive": []}
    text = " | ".join(t for _, t in pf.findings(r))
    assert "Idle Card" in text and "Fine Card" not in text
    assert "Stuck Card" in text and "land in hand" in text and "lethal" in text


if __name__ == "__main__":
    test_what_counts_as_idle()
    test_removal_is_set_apart()
    test_an_audit_runs_and_counts()
    test_findings_thresholds()
    print("ok")
