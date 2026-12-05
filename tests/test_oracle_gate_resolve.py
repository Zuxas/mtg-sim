"""The noise-robust Oracle gate: a disputed card is a real FAIL only when it
regresses in every pass; a verdict that flips is INCONCLUSIVE, not a pass.
Run: python tests/test_oracle_gate_resolve.py"""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from oracle_gate_classify import resolve_disputed, main


def _out(verdicts):
    """A fake verifier output block from {card: PASS|FAIL|UNVERIFIED}."""
    lines = []
    for card, v in verdicts.items():
        if v == "UNVERIFIED":
            lines.append(f"  ERROR {card} -- Gemma unavailable")
        else:
            lines.append(f"  {v}  {card}")
    return "\n".join(lines)


def test_reproducible_regression_is_fail():
    base = [_out({"Bolt": "PASS"})] * 3
    head = [_out({"Bolt": "FAIL"})] * 3
    assert resolve_disputed(["Bolt"], base, head) == (["Bolt"], [])


def test_a_flip_is_inconclusive_not_a_pass():
    # regressed in pass 1, but base flips to FAIL in passes 2-3 (noise)
    base = [_out({"Giant Growth": "PASS"}), _out({"Giant Growth": "FAIL"}),
            _out({"Giant Growth": "FAIL"})]
    head = [_out({"Giant Growth": "FAIL"})] * 3
    fails, inconclusive = resolve_disputed(["Giant Growth"], base, head)
    assert fails == [] and inconclusive == ["Giant Growth"]


def test_unverified_pass_cannot_confirm():
    base = [_out({"X": "PASS"})] * 3
    head = [_out({"X": "FAIL"}), _out({"X": "UNVERIFIED"}), _out({"X": "FAIL"})]
    assert resolve_disputed(["X"], base, head) == ([], ["X"])


def test_two_cards_split():
    base = [_out({"Real": "PASS", "Noise": "PASS"}),
            _out({"Real": "PASS", "Noise": "PASS"}),
            _out({"Real": "PASS", "Noise": "FAIL"})]
    head = [_out({"Real": "FAIL", "Noise": "FAIL"})] * 3
    fails, inconclusive = resolve_disputed(["Real", "Noise"], base, head)
    assert fails == ["Real"] and inconclusive == ["Noise"]


def test_cli_resolve_exit_and_lines():
    with tempfile.TemporaryDirectory() as d:
        def w(name, verdicts):
            p = os.path.join(d, name); open(p, "w").write(_out(verdicts)); return p
        b = [w(f"b{i}", {"Real": "PASS", "Noise": "PASS" if i < 2 else "FAIL"}) for i in range(3)]
        h = [w(f"h{i}", {"Real": "FAIL", "Noise": "FAIL"}) for i in range(3)]
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["apl/x.py", "--resolve", "--disputed", "Real, Noise",
                       "--base", *b, "--head", *h])
        out = buf.getvalue()
        assert rc == 1
        assert "FAIL Real" in out and "INCONCLUSIVE Noise" in out


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
