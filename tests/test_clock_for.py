"""sim_bridge.clock_for: a deck's clock depends on the format (#209)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sim_bridge import ARCHETYPE_CLOCKS, _infer_archetype_key, avg_kill_turn, clock_for


def test_modern_and_standard_izzet_prowess_are_different_decks():
    modern = clock_for("Izzet Prowess", "modern")
    standard = clock_for("Izzet Prowess", "standard")
    assert modern is ARCHETYPE_CLOCKS["izzetprowessmodern"]
    assert standard is ARCHETYPE_CLOCKS["izzetprowessstandard"]
    assert avg_kill_turn(modern) < avg_kill_turn(standard) - 1


def test_a_format_without_its_own_clock_does_not_borrow_another_formats():
    assert clock_for("Izzet Prowess", "pioneer") is ARCHETYPE_CLOCKS["unknown"]
    assert clock_for("Izzet Prowess") is ARCHETYPE_CLOCKS["izzetprowess"]   # no format given


def test_falls_back_to_the_plain_key_then_unknown():
    plain = ARCHETYPE_CLOCKS[_infer_archetype_key("Boros Energy")]
    assert clock_for("Boros Energy", "modern") is plain
    assert clock_for("Boros Energy") is plain
    assert clock_for("No Such Deck At All", "modern") is ARCHETYPE_CLOCKS["unknown"]


if __name__ == "__main__":
    test_modern_and_standard_izzet_prowess_are_different_decks()
    test_a_format_without_its_own_clock_does_not_borrow_another_formats()
    test_falls_back_to_the_plain_key_then_unknown()
    print("ok")
