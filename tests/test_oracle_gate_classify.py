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




APL = '''PACT = "Summoner's Pact"
VIGOR = "Amulet of Vigor"
''' + "# padding\n" * 12 + '''

class X:
    def cast_pact(self, gs):
        if gs.mana >= 4:
            gs.cast(PACT)
        self.step_0(gs)
        self.step_1(gs)
        self.step_2(gs)
        self.step_3(gs)
        self.step_4(gs)
        self.step_5(gs)
        self.step_6(gs)
        self.step_7(gs)
        self.step_8(gs)
        self.step_9(gs)
        self.step_10(gs)
        self.step_11(gs)

    def play_amulet(self, gs):
        gs.cast(VIGOR)
        self.other_0(gs)
        self.other_1(gs)
        self.other_2(gs)
        self.other_3(gs)
        self.other_4(gs)
        self.other_5(gs)
        self.other_6(gs)
        self.other_7(gs)
        self.other_8(gs)
        self.other_9(gs)
        self.other_10(gs)
        self.other_11(gs)

    def scapeshift(self, gs):
        gs.cast("Scapeshift")
'''
# a one-line change inside cast_pact (line 7 of the new file)
DIFF = """--- a/apl/x_match.py
+++ b/apl/x_match.py
@@ -19 +19 @@
-        if gs.mana >= 2:
+        if gs.mana >= 4:
"""


def test_only_cards_near_the_changed_lines_are_in_scope():
    cards = ["Summoner's Pact", "Amulet of Vigor", "Scapeshift"]
    assert g.cards_in_scope(APL, DIFF, cards) == ["Summoner's Pact"]      # via the PACT constant
    lit = DIFF.replace("@@ -19 +19 @@", "@@ -49 +49 @@")                        # the Scapeshift line
    assert g.cards_in_scope(APL, lit, cards) == ["Scapeshift"]             # via the literal name
    assert g.cards_in_scope(APL, "", cards) == []                           # diff touches no card


def test_a_card_named_on_a_changed_line_is_in_scope_even_outside_a_function():
    diff = '@@ -2 +2 @@\n-VIGOR = "Amulet of Vigour"\n+VIGOR = "Amulet of Vigor"\n'
    assert g.cards_in_scope(APL, diff, ["Amulet of Vigor", "Scapeshift"]) == ["Amulet of Vigor"]


def test_unparseable_source_keeps_every_card_in_scope():
    assert g.cards_in_scope("def broken(:\n", DIFF, ["A", "B"]) == ["A", "B"]


def test_end_to_end_with_a_diff(tmp=None):
    import subprocess
    import tempfile
    d = tempfile.mkdtemp()
    apl, diff = os.path.join(d, "x_match.py"), os.path.join(d, "x.diff")
    open(apl, "w", encoding="utf-8").write(APL)
    open(diff, "w", encoding="utf-8").write(DIFF)
    out = ("  ERROR Summoner's Pact -- Gemma unavailable: empty response from Ollama\n"
           "  FAIL  Amulet of Vigor\n  FAIL  Scapeshift\n")
    script = os.path.join(os.path.dirname(g.BASELINE), "..", "scripts", "oracle_gate_classify.py")
    r = subprocess.run([sys.executable, script, apl, "--diff", diff], input=out, text=True, capture_output=True)
    assert r.returncode == 0, r.stdout                 # the two FAILs are outside the diff
    assert "UNVERIFIED Summoner's Pact" in r.stdout and "OUT-OF-SCOPE 2" in r.stdout
    assert "NEW " not in r.stdout


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
