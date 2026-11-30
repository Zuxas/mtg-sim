"""Classify one file's oracle-verifier output against the known baseline (#147).

The verifier re-checks every card in a touched APL, and most files already
carry discrepancies on main, so a red gate said nothing about the PR. This
reports only FAILs that are NOT already recorded for that file in
tests/oracle_baseline.json.

  python scripts/oracle_gate_classify.py apl/x_match.py < verifier_output
      prints "NEW <card>" per new discrepancy; exit 1 if any, else 0
  python scripts/oracle_gate_classify.py --update apl/x_match.py < verifier_output
      records this run's FAILs as the file's baseline (do this on main, after
      triage: a real gap gets an issue, an accepted simplification stays here)
"""
import json
import os
import re
import sys

BASELINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "tests", "oracle_baseline.json")
_FAIL = re.compile(r"^\s*FAIL\s{2,}(.+?)\s*$")


def failed_cards(output):
    """Card names on '  FAIL  <card>' lines (not the 'Results: .. FAIL' summary)."""
    return sorted({m.group(1) for m in map(_FAIL.match, output.splitlines()) if m})


def new_failures(path, output, baseline):
    known = set(baseline.get(path.replace("\\", "/"), []))
    return [c for c in failed_cards(output) if c not in known]


def main(argv):
    update = "--update" in argv
    path = [a for a in argv if not a.startswith("--")][0].replace("\\", "/")
    output = sys.stdin.read()
    baseline = json.load(open(BASELINE, encoding="utf-8")) if os.path.exists(BASELINE) else {}
    if update:
        baseline[path] = failed_cards(output)
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(baseline, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"baseline for {path}: {len(baseline[path])} known discrepancies")
        return 0
    new = new_failures(path, output, baseline)
    for card in new:
        print(f"NEW {card}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
