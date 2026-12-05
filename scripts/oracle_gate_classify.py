"""Classify one file's oracle-verifier output against the known baseline (#147).

The verifier re-checks every card in a touched APL, and most files already
carry discrepancies on main, so a red gate said nothing about the PR. This
reports only FAILs that are NOT already recorded for that file in
tests/oracle_baseline.json.

  python scripts/oracle_gate_classify.py apl/x_match.py < verifier_output
      prints "NEW <card>" per new discrepancy; exit 1 if any, else 0
  python scripts/oracle_gate_classify.py apl/x_match.py --diff x.diff < verifier_output
      as above, but only for cards the diff touches (named in a changed line
      or within a few lines of one); also prints "UNVERIFIED <card>" for
      touched cards the model gave no answer for
  python scripts/oracle_gate_classify.py apl/x_match.py --diff x.diff --base base_output < verifier_output
      relative gate (what CI runs): base_output is the verifier's output for
      the file as it is on the base branch. A card counts only if it PASSES
      there and FAILS here (or is new and fails). No baseline file is used.
  python scripts/oracle_gate_classify.py apl/x_match.py --resolve \
      --disputed "A,B" --base base1.out base2.out base3.out \
      --head head1.out head2.out head3.out
      confirm cards a first pass flagged, across repeated passes: a card is
      FAIL only if it regressed in EVERY pass (reproducible); one that
      regressed in some passes but not others is INCONCLUSIVE (the model's
      verdict flips -- it needs a human and does not auto-pass). exit 1 if any
      FAIL or INCONCLUSIVE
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


_UNAVAILABLE = re.compile(r"^\s*ERROR\s+(.+?)\s+--\s+Gemma unavailable")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


_PASS = re.compile(r"^\s*PASS\s{2,}(.+?)\s*$")


def verdicts(output):
    """{card: "PASS" | "FAIL" | "UNVERIFIED"} from one verifier run."""
    out = {}
    for line in output.splitlines():
        for rx, v in ((_PASS, "PASS"), (_FAIL, "FAIL"), (_UNAVAILABLE, "UNVERIFIED")):
            m = rx.match(line)
            if m:
                out[m.group(1)] = v
    return out


def regressions(base_output, head_output):
    """Relative gate: what got worse between the base file and the PR's file,
    judged by the same model in the same run.

    Returns (regressed, unverified): a card REGRESSED if it fails on the PR and
    passed on the base, or fails on the PR and is not in the base at all (new
    card). A card that fails on both is the simulator's known simplification,
    not this PR's doing. UNVERIFIED: the model gave no answer on either side."""
    base, head = verdicts(base_output), verdicts(head_output)
    regressed, unverified = [], []
    for card, v in sorted(head.items()):
        b = base.get(card)
        if v == "UNVERIFIED" or b == "UNVERIFIED":
            unverified.append(card)
        elif v == "FAIL" and b in ("PASS", None):
            regressed.append(card)
    return regressed, unverified


def _regressed_in(base_output, head_output, card):
    b, h = verdicts(base_output), verdicts(head_output)
    return h.get(card) == "FAIL" and b.get(card) in ("PASS", None)


def resolve_disputed(disputed, base_outputs, head_outputs):
    """Decide each disputed card across repeated verifier passes.

    base_outputs/head_outputs are the verifier's output per pass (the base side
    and the head side), aligned pass-by-pass. A card is FAIL only if it
    regressed (fails on head, passed on base) in EVERY pass -- a reproducible
    new discrepancy. A card that regressed in some passes but not others is
    INCONCLUSIVE: the model's verdict flips, so it needs a human and does not
    auto-pass. Returns (fails, inconclusive), each sorted.
    """
    n = len(head_outputs)
    assert len(base_outputs) == n and n >= 1
    fails, inconclusive = [], []
    for card in sorted(set(disputed)):
        hits = sum(_regressed_in(base_outputs[i], head_outputs[i], card)
                   for i in range(n))
        (fails if hits == n else inconclusive).append(card)
    return fails, inconclusive


def unverified_cards(output):
    return sorted({m.group(1) for m in map(_UNAVAILABLE.match, output.splitlines()) if m})


CONTEXT = 6   # lines either side of a changed line that count as touched


def touched_text(source, diff):
    """The text a diff can be said to touch: its added and removed lines plus
    CONTEXT lines either side in the new file. (Whole-function scope was tried
    first: one edit in a 400-line main_phase put every card in scope again.)
    Limit: a change to a helper is not tied to the cards it handles unless
    one is named within CONTEXT lines."""
    src = source.splitlines()
    keep, lines = set(), []
    for line in diff.splitlines():
        m = _HUNK.match(line)
        if m:
            start, count = int(m.group(1)), int(m.group(2) or 1)
            keep.update(range(start - CONTEXT, start + max(count, 1) + CONTEXT))
        elif line[:1] in "+-" and not line.startswith(("+++", "---")):
            lines.append(line[1:])
    lines.extend(src[n - 1] for n in sorted(keep) if 1 <= n <= len(src))
    return "\n".join(lines)


def cards_in_scope(source, diff, cards):
    """Of `cards`, those the diff touches: named directly in the touched text,
    or through a constant (`BOLT = "Lightning Bolt"`) that appears in it."""
    import ast
    text = touched_text(source, diff)
    consts = {}
    try:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        consts.setdefault(node.value.value, set()).add(t.id)
    except SyntaxError:
        return list(cards)
    out = []
    for card in cards:
        names = consts.get(card, set())
        if card in text or any(re.search(r"\b%s\b" % re.escape(n), text) for n in names):
            out.append(card)
    return out


def _multi(argv, flag):
    """Values after `flag` up to the next --option (for --head/--base lists)."""
    if flag not in argv:
        return None, argv
    i = argv.index(flag)
    vals = []
    j = i + 1
    while j < len(argv) and not argv[j].startswith("--"):
        vals.append(argv[j]); j += 1
    return vals, argv[:i] + argv[j:]


def _resolve_main(argv):
    disputed_arg = ""
    if "--disputed" in argv:
        i = argv.index("--disputed")
        disputed_arg = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    head_files, argv = _multi(argv, "--head")
    base_files, argv = _multi(argv, "--base")
    disputed = [c.strip() for c in disputed_arg.split(",") if c.strip()]
    rd = lambda f: open(f, encoding="utf-8", errors="replace").read()
    heads = [rd(f) for f in (head_files or [])]
    bases = [rd(f) for f in (base_files or [])]
    fails, inconclusive = resolve_disputed(disputed, bases, heads)
    for card in fails:
        print(f"FAIL {card}")
    for card in inconclusive:
        print(f"INCONCLUSIVE {card}")
    return 1 if (fails or inconclusive) else 0


def main(argv):
    if "--resolve" in argv:
        return _resolve_main([a for a in argv if a != "--resolve"])
    update = "--update" in argv
    diff_path = None
    if "--diff" in argv:
        i = argv.index("--diff")
        diff_path = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    base_path = None
    if "--base" in argv:
        i = argv.index("--base")
        base_path = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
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
    if base_path:
        # Relative: compare with the verifier's run on the base version.
        new, unverified = regressions(
            open(base_path, encoding="utf-8", errors="replace").read(), output)
    else:
        new = new_failures(path, output, baseline)
        unverified = unverified_cards(output)
    if diff_path:
        # Only cards the diff touches count. The verdicts vary run to run on
        # unchanged code, so a card this PR did not touch proves nothing (#147).
        source = open(path, encoding="utf-8").read()
        diff = open(diff_path, encoding="utf-8", errors="replace").read()
        skipped = len(new) + len(unverified)
        new = cards_in_scope(source, diff, new)
        unverified = cards_in_scope(source, diff, unverified)
        skipped -= len(new) + len(unverified)
        if skipped:
            print(f"OUT-OF-SCOPE {skipped} card(s) the diff does not touch")
    for card in new:
        print(f"NEW {card}")
    for card in unverified:
        print(f"UNVERIFIED {card}")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
