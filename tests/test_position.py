"""A position written out of a running game loads back as the same position and plays on
(engine/position.py)."""
import contextlib
import io
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from data.deck import load_deck_from_file
from engine.match_engine import continue_match, start_match
from engine.position import ZONES, export_position, load_position

A, B = "borosenergypostban", "esperblinkpostban"


def _zone(gs, z):
    return [(c.name, c.type_line, str(c.power), str(c.toughness), bool(c.tapped),
             bool(c.summoning_sickness), c.counters) for c in getattr(gs.zones, z)]


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        da = load_deck_from_file(APL_REGISTRY[A][2])[0]
        db = load_deck_from_file(APL_REGISTRY[B][2])[0]
        pa, pb = get_match_apl(A), get_match_apl(B)
    checked = wins = 0
    for seed in (21, 22, 23, 24, 25, 26):
        with contextlib.redirect_stdout(io.StringIO()):
            random.seed(seed)
            run = start_match(pa, da, pb, db, True, 40, seed)
            if continue_match(run, until_turn=5) is not None:
                continue
            pos = json.loads(json.dumps(export_position(run)))      # plain data, survives JSON
            again = load_position(pos, get_match_apl(A), get_match_apl(B))
        assert again.turn == run.turn and again.pending == run.pending
        for old, new in ((run.mgs.gs_a, again.mgs.gs_a), (run.mgs.gs_b, again.mgs.gs_b)):
            assert new.life == old.life
            for z in ZONES:
                assert _zone(new, z) == _zone(old, z), (seed, z)
        with contextlib.redirect_stdout(io.StringIO()):
            result = continue_match(again, reseed=seed)
        assert result.winner in ("a", "b")
        wins += result.winner == "a"
        checked += 1
    assert checked >= 4, checked

    # A position typed by hand: a token needs its type line and size, a real card only a name.
    pos["a"]["battlefield"].append({"name": "Cat Warrior", "type_line": "Token Creature - Cat Warrior",
                                    "power": "2", "toughness": "1", "mana_cost": "", "cmc": 0,
                                    "oracle_text": "", "summoning_sickness": True})
    pos["a"]["hand"].append({"name": "Lightning Bolt"})
    with contextlib.redirect_stdout(io.StringIO()):
        typed = load_position(pos, get_match_apl(A), get_match_apl(B))
    cat = typed.mgs.gs_a.zones.battlefield[-1]
    assert cat.name == "Cat Warrior" and cat.power == "2" and cat.summoning_sickness
    assert typed.mgs.gs_a.zones.hand[-1].name == "Lightning Bolt"
    try:
        load_position({**pos, "a": {**pos["a"], "hand": [{"name": "No Such Card Xyzzy"}]}},
                      get_match_apl(A), get_match_apl(B))
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown card with no description must be refused")
    # Not strict: the unknown card is a 1/1 token on the battlefield, dropped elsewhere.
    loose = {**pos, "a": {**pos["a"], "hand": [{"name": "No Such Card Xyzzy"}],
                          "battlefield": pos["a"]["battlefield"] + [{"name": "Mystery Token"}]}}
    skipped = []
    with contextlib.redirect_stdout(io.StringIO()):
        run = load_position(loose, get_match_apl(A), get_match_apl(B), strict=False, skipped=skipped)
    assert sorted(skipped) == ["Mystery Token", "No Such Card Xyzzy"]
    assert run.mgs.gs_a.zones.hand == [] and run.mgs.gs_a.zones.battlefield[-1].power == "1"
    print("ok", checked, "positions written, loaded and played on")


if __name__ == "__main__":
    main()
