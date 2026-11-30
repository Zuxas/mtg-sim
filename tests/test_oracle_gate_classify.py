"""#147: the oracle gate fails only on discrepancies that are not in the baseline.

Run: python tests/test_oracle_gate_classify.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import oracle_gate_classify as g

OUT = """--- Verifying apl/x_match.py ---
  ERROR Summoner's Pact -- Gemma unavailable: empty response from Ollama
  PASS  Amulet of Vigor
  FAIL  Scapeshift
         RESULT: FAIL
         DISCREPANCIES:
  FAIL  Urza's Saga
Results: 1 PASS  2 FAIL  (of 3 checked)
"""


def test_fail_lines_are_parsed_and_the_summary_is_not():
    assert g.failed_cards(OUT) == ["Scapeshift", "Urza's Saga"]


def test_known_discrepancies_do_not_fail_the_gate():
    base = {"apl/x_match.py": ["Scapeshift", "Urza's Saga"]}
    assert g.new_failures("apl/x_match.py", OUT, base) == []
    assert g.new_failures("apl\\\\x_match.py".replace("\\\\", "\\"), OUT, base) == []


def test_a_new_discrepancy_and_an_unknown_file_do():
    assert g.new_failures("apl/x_match.py", OUT, {"apl/x_match.py": ["Scapeshift"]}) == ["Urza's Saga"]
    assert g.new_failures("apl/y_match.py", OUT, {}) == ["Scapeshift", "Urza's Saga"]


def test_shipped_baseline_is_sorted_json_for_real_files():
    import json
    base = json.load(open(g.BASELINE, encoding="utf-8"))
    root = os.path.dirname(os.path.dirname(g.BASELINE))
    for path, cards in base.items():
        assert os.path.exists(os.path.join(root, path)), path
        assert cards == sorted(set(cards)), path


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
