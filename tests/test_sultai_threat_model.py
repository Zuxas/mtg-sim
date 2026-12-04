"""OPP_THREAT_MODEL['sultaicontrol'] is counted from the committed list (#132)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl.aware_match_apl import OPP_THREAT_MODEL
from data.deck import load_deck_from_file


def test_model_matches_the_instants_in_the_list():
    main, _ = load_deck_from_file("decks/sultai_control_standard.txt")
    instants = [c for c in main if "Instant" in (c.type_line or "")]
    removal = sum("Destroy target" in (c.oracle_text or "")
                  and "Counter target" not in c.oracle_text for c in instants)
    counters = sum("Counter target" in (c.oracle_text or "") for c in instants)
    model = OPP_THREAT_MODEL["sultaicontrol"]
    assert (model["removal"], model["counters"]) == (removal, counters) == (6, 2)
    assert model["rep_mana"] == max(c.cmc for c in instants
                                    if "target" in (c.oracle_text or "").lower())


if __name__ == "__main__":
    test_model_matches_the_instants_in_the_list()
    print("ok")
