"""#136: against an opponent that does nothing, a deck should kill about as
fast in a match as it does goldfishing.

For every match APL with a deck file: the goldfish APL's average kill turn
(200 games) and the match APL's average kill turn against the passive
opponent from test_passive_opponent (40 games). The gap is match minus
goldfish. Both are capped scores over every game played: the goldfish stops
at its APL's max_turns, so on both paths a game with no kill by then (a late
kill, a loss, a tie, a stall) scores max_turns + 1 (#167). Without the cap
the match mean averaged late kills the goldfish never reaches, and a deck
that never won in a match dropped out of the check. A big positive gap is a match APL that plays worse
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


def capped_mean(kill_turns, games, horizon):
    """Mean kill turn over `games` games; a game with no kill by `horizon`
    (late or missing) scores horizon + 1."""
    on_time = [k for k in kill_turns if k <= horizon]
    return (sum(on_time) + (games - len(on_time)) * (horizon + 1)) / games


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
                gold_apl = get_apl(key)
                horizon = gold_apl.max_turns
                gold_kills = run_simulation(gold_apl, main, n=N_GOLDFISH, on_play=True,
                                            seed=SEED).kill_turns
                kills = []
                for i in range(N_MATCH):
                    r = run_match(_load_class(module, cls)(), main, _passive(), main,
                                  on_play=i % 2 == 0, seed=SEED + i)
                    if r.won and not r.tie:
                        kills.append(r.kill_turn)
            except Exception:
                continue        # crashes are test_passive_opponent's job
        if not gold_kills:
            continue            # the goldfish never kills: nothing to compare against
        gold = capped_mean(gold_kills, N_GOLDFISH, horizon)
        match = capped_mean(kills, N_MATCH, horizon)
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


def test_capped_mean_counts_late_and_missing_kills():
    # #167: at a T14 horizon, late and missing match kills must cost the
    # deck, not drop out. Goldfish: 40 T10 kills.
    gold = capped_mean([10] * 40, 40, 14)
    assert gold == 10
    assert capped_mean([10] * 40, 40, 14) - gold == 0
    assert capped_mean([10] + [16] * 39, 40, 14) - gold == 39 * 5 / 40
    assert capped_mean([16] * 40, 40, 14) - gold == 5
    assert capped_mean([], 40, 14) - gold == 5          # no win at all
    for match in ([10] + [16] * 39, [16] * 40, []):
        g = capped_mean(match, 40, 14) - gold
        assert worse({"__no_such_deck__": {"gap": g}}), match


def test_match_kill_turn_did_not_drift_from_goldfish():
    bad = worse(gaps())
    assert not bad, f"match kill turn moved away from the goldfish kill turn: {bad}"


if __name__ == "__main__":
    test_capped_mean_counts_late_and_missing_kills()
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
