"""#136: against an opponent that does nothing, a deck should kill about as
fast in a match as it does goldfishing.

For every match APL with a deck file: the goldfish APL's average kill turn
(200 games) and the match APL's average kill turn against the passive
opponent from test_passive_opponent (40 games, wins only). The gap is
match minus goldfish. A big positive gap is a match APL that plays worse
than its own goldfish; a big negative one is a match APL (or the match
loop) doing something the goldfish path does not allow.

About half the decks are within half a turn today and the rest are not,
so this is a ratchet, like the calibration check: gaps are recorded in
tests/passive_kill_turn_baseline.json and a deck fails when its gap moves
more than TOLERANCE turns further from zero than recorded.

Run: python tests/test_passive_kill_turn.py            (check)
     python tests/test_passive_kill_turn.py --update   (rewrite the baseline)
"""
import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
BASELINE = os.path.join(ROOT, "tests", "passive_kill_turn_baseline.json")
N_GOLDFISH, N_MATCH, SEED, TOLERANCE = 200, 40, 100, 1.0


def gaps():
    """{registry key: {"goldfish", "match", "gap"}} for decks with both numbers."""
    from test_passive_opponent import _passive
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class, get_apl
    from data.deck import load_deck_from_file
    from engine.match_runner import run_match
    from engine.runner import run_simulation
    out, seen = {}, set()
    for key, (module, cls) in sorted(MATCH_APL_REGISTRY.items()):
        deck = (APL_REGISTRY.get(key) or (None, None, None))[2]
        if not (isinstance(deck, str) and deck.endswith(".txt")) or (cls, deck) in seen:
            continue
        seen.add((cls, deck))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                main, _sb = load_deck_from_file(os.path.join(ROOT, deck))
                dist = run_simulation(get_apl(key), main, n=N_GOLDFISH, on_play=True,
                                      seed=SEED).kill_turn_distribution()
                kills = []
                for i in range(N_MATCH):
                    r = run_match(_load_class(module, cls)(), main, _passive(), main,
                                  on_play=i % 2 == 0, seed=SEED + i)
                    if r.won and not r.tie:
                        kills.append(r.kill_turn)
            except Exception:
                continue        # crashes are test_passive_opponent's job
        if not dist or not kills:
            continue            # no goldfish kill, or no match win: nothing to compare
        gold = sum(k * v for k, v in dist.items()) / sum(dist.values())
        match = sum(kills) / len(kills)
        out[key] = {"goldfish": round(gold, 2), "match": round(match, 2),
                    "gap": round(match - gold, 2)}
    return out


def worse(now):
    known = json.load(open(BASELINE, encoding="utf-8"))
    bad = {}
    for key, v in now.items():
        was = known.get(key, {"gap": 0.0})["gap"]     # a new deck is held to +/- TOLERANCE
        if abs(v["gap"]) > abs(was) + TOLERANCE:
            bad[key] = {"gap_now": v["gap"], "gap_recorded": was}
    return bad


def test_match_kill_turn_did_not_drift_from_goldfish():
    bad = worse(gaps())
    assert not bad, f"match kill turn moved away from the goldfish kill turn: {bad}"


if __name__ == "__main__":
    now = gaps()
    if "--update" in sys.argv:
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(now, f, indent=1, sort_keys=True)
            f.write("\n")
    else:
        bad = worse(now)
        assert not bad, f"match kill turn moved away from the goldfish kill turn: {bad}"
    within = sum(abs(v["gap"]) <= 0.5 for v in now.values())
    print(f"decks: {len(now)}  within half a turn: {within}  "
          f"slower in a match by over a turn: {sum(v['gap'] > 1 for v in now.values())}  "
          f"faster by over a turn: {sum(v['gap'] < -1 for v in now.values())}")
