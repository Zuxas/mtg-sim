"""The Oracle gate follows a match pilot into the pilot it delegates to.
Run: python tests/test_oracle_gate_files.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from oracle_gate_files import delegated_to, gate_files


def _tree(tmp):
    os.makedirs(os.path.join(tmp, "apl"))
    def w(name, text):
        open(os.path.join(tmp, "apl", name), "w").write(text)
    w("big.py", "class Big: pass\n")
    w("big_match.py", "import apl.big as g\nfrom apl.match_apl import MatchAPL\n")
    w("other_match.py", "from apl.shared_plan import Plan\n")
    w("shared_plan.py", "class Plan: pass\n")
    w("lonely.py", "x = 1\n")
    w("match_apl.py", "class MatchAPL: pass\n")
    return tmp


def test_match_pilots_and_what_they_delegate_to():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root = _tree(tmp)
        assert delegated_to(root) == {"apl/big.py", "apl/shared_plan.py"}
        changed = ["apl/big.py", "apl/big_match.py", "apl/lonely.py", "apl/match_apl.py",
                   "engine/x.py", "apl/gone.py"]
        assert gate_files(changed, root) == ["apl/big.py", "apl/big_match.py"]
        assert gate_files(["apl/shared_plan.py"], root) == ["apl/shared_plan.py"]
        assert gate_files(["apl/lonely.py", "README.md"], root) == []


def test_the_real_tree_has_delegates():
    assert "apl/izzet_prowess_standard.py" in delegated_to()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
