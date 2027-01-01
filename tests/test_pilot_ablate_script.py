"""scripts/pilot_ablate.py: the variants it builds, and the flag on a rule the base beats."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import pilot_ablate
from apl.match_apl import GenericMatchAPL, MatchAPL


def main():
    class Mine(GenericMatchAPL):
        def declare_blockers(self, gs, opponent, attackers):
            return {}

    got = dict(pilot_ablate.variants(Mine))
    assert list(got) == ["as written", "base declare_blockers"], list(got)
    assert got["as written"] is Mine
    swapped = got["base declare_blockers"]
    assert issubclass(swapped, Mine) and swapped.declare_blockers is MatchAPL.declare_blockers
    assert swapped.main_phase_match is Mine.main_phase_match, "only the one rule is swapped"
    assert [l for l, _ in pilot_ablate.variants(GenericMatchAPL)] == ["as written"], "nothing overridden, nothing to swap"

    text = pilot_ablate.report("deck", ["x", "y"], 300,
                               [("as written", [40.0, 50.0]), ("base declare_blockers", [46.0, 51.0]),
                                ("base declare_attackers", [30.0, 44.0])])
    lines = text.splitlines()
    assert "look at the pilot's own" in lines[3] and "look at" not in lines[4] and "look at" not in lines[2]
    assert pilot_ablate.main([]) == 2
    print("ok")


if __name__ == "__main__":
    main()
