"""Which pilot files the Oracle gate must verify for a set of changed files.

  git diff --name-only BASE HEAD | python scripts/oracle_gate_files.py

Prints one space-separated line:
- every changed match pilot (apl/*_match.py), as before; and
- every other changed apl/*.py file that a match pilot imports from. A match
  pilot can be a thin delegate (apl/amulet_titan_match.py runs
  apl/amulet_titan.py); checking only the delegate would pass a change to
  the card logic unread.
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_MATCH = re.compile(r"^apl/[A-Za-z0-9_/]+_match\.py$")
_IMPORT = re.compile(r"^\s*(?:from\s+(apl\.\w+)\s+import|import\s+(apl\.\w+))", re.M)
# shared base classes, not a deck's pilot
_FRAMEWORK = {"apl/match_apl.py", "apl/aware_match_apl.py", "apl/base_apl.py",
              "apl/mulligan.py", "apl/__init__.py"}


def delegated_to(root=ROOT):
    """apl files that some match pilot imports from."""
    out = set()
    for path in glob.glob(os.path.join(root, "apl", "**", "*_match.py"), recursive=True):
        for a, b in _IMPORT.findall(open(path, encoding="utf-8", errors="replace").read()):
            out.add((a or b).replace(".", "/") + ".py")
    return out - _FRAMEWORK


def gate_files(changed, root=ROOT):
    changed = [c.strip().replace("\\", "/") for c in changed if c.strip()]
    targets = delegated_to(root)
    return [c for c in changed
            if _MATCH.match(c) or (c in targets and os.path.exists(os.path.join(root, c)))]


if __name__ == "__main__":
    print(" ".join(gate_files(sys.stdin.read().splitlines())))
