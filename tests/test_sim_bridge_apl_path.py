"""#129: get_kill_distribution runs the deck's APL instead of always falling
back to the hardcoded clock table.

Run: python tests/test_sim_bridge_apl_path.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


def test_apl_path_is_taken_for_a_known_deck():
    import sim_bridge
    from data.deck import load_deck_from_file
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        main, _ = load_deck_from_file("decks/boros_energy_modern.txt")
        dist = sim_bridge.get_kill_distribution("Boros Energy", mainboard=main, n_sim=200)
    log = out.getvalue()
    assert "APL sim (avg" in log, log[-400:]
    assert "Clock fallback" not in log and "APL sim failed" not in log, log[-400:]
    assert dist


def test_unknown_deck_still_falls_back():
    import sim_bridge
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        dist = sim_bridge.get_kill_distribution("Completely Unknown Brew Xyz")
    assert dist and "Clock fallback" in out.getvalue()


if __name__ == "__main__":
    test_apl_path_is_taken_for_a_known_deck()
    test_unknown_deck_still_falls_back()
    print("test_sim_bridge_apl_path: OK")
