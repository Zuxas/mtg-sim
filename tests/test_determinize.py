"""determinize() hides what the viewer cannot see and nothing else
(docs/PILOT-STEP2-DESIGN.md, 2b)."""
import collections
import contextlib
import io
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from data.deck import load_deck_from_file
from engine.match_engine import continue_match, start_match
from engine.search import determinize

A, B = "borosenergypostban", "esperblinkpostban"
ZONES = ("hand", "library", "battlefield", "graveyard", "exile")


def _names(gs, zone):
    return [c.name for c in getattr(gs.zones, zone)]


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        da = load_deck_from_file(APL_REGISTRY[A][2])[0]
        db = load_deck_from_file(APL_REGISTRY[B][2])[0]
        pa, pb = get_match_apl(A), get_match_apl(B)
        random.seed(11)
        run = start_match(pa, da, pb, db, True, 40, 11)
        assert continue_match(run, until_turn=4) is None
    twin = determinize(run.copy(), 'a', random.Random(5))
    me, opp = run.mgs.gs_a, run.mgs.gs_b
    me2, opp2 = twin.mgs.gs_a, twin.mgs.gs_b

    # What the viewer can see is untouched.
    assert _names(me2, "hand") == _names(me, "hand")
    for gs, gs2 in ((me, me2), (opp, opp2)):
        for zone in ("battlefield", "graveyard", "exile"):
            assert _names(gs2, zone) == _names(gs, zone), zone
    # The viewer's library: same cards, new order.
    assert collections.Counter(_names(me2, "library")) == collections.Counter(_names(me, "library"))
    assert _names(me2, "library") != _names(me, "library")
    # The opponent: same hand size, same hand+library cards, dealt afresh.
    assert len(opp2.zones.hand) == len(opp.zones.hand)
    assert (collections.Counter(_names(opp2, "hand") + _names(opp2, "library"))
            == collections.Counter(_names(opp, "hand") + _names(opp, "library")))
    assert _names(opp2, "hand") + _names(opp2, "library") != _names(opp, "hand") + _names(opp, "library")
    # The original game was not touched, and the hidden copy still plays to an end.
    assert len(run.mgs.gs_a.zones.library) == len(me2.zones.library)
    with contextlib.redirect_stdout(io.StringIO()):
        result = continue_match(twin, reseed=3)
    assert result.winner in ('a', 'b')
    print("ok")


if __name__ == "__main__":
    main()
