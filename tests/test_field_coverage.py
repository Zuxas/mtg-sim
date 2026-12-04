"""scripts/field_coverage.py: which archetypes of a field the sim can play (#138)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.field_coverage import classify, coverage

APL = {"own": ("apl.own_deck", "X", "decks/own_deck_standard.txt"),
       "lent": ("apl.lent", "X", "decks/lent_standard.txt"),
       "gold": ("apl.gold", "X", "decks/gold_standard.txt"),
       "modernonly": ("apl.m", "X", "decks/modern_only_modern.txt")}
MATCH = {"own": ("apl.own_deck_standard_match", "M"),
         "lent": ("apl.someone_else_match", "M"),
         "modernonly": ("apl.modern_only_match", "M")}


def _status(name, cfg=None, illegal=()):
    return classify(name, cfg or {}, "standard", APL, MATCH, {}, set(illegal))


def test_each_status():
    assert _status("Own")[0] == "dedicated"
    assert _status("Lent")[0] == "shared"            # pilot written for another deck
    assert _status("Gold")[0] == "goldfish"          # no match pilot
    assert _status("Nobody")[0] == "missing"
    assert _status("Modern Only")[0] == "missing"    # only a Modern list exists


def test_key_override_and_banned_flag():
    cfg = {"keys": {"The Deck": "own"}}
    assert _status("The Deck", cfg, ["decks/own_deck_standard.txt"]) == \
        ("dedicated", "own", "decks/own_deck_standard.txt", True)


def test_current_standard_field_reports_real_shares():
    rows = coverage("standard_current")
    by = {r[0]: r for r in rows}
    assert by["Jund Sacrifice"][2] == "missing"      # 4.9% of seats, no pilot
    assert by["Mono Green Landfall"][2] == "dedicated"
    assert by["Dimir Midrange"][3] == "dimirmidrangestd"
    # observed shares, never renormalized over what the sim can play
    assert sum(r[1] for r in rows) < 70


if __name__ == "__main__":
    test_each_status(); test_key_override_and_banned_flag()
    test_current_standard_field_reports_real_shares()
    print("ok")
