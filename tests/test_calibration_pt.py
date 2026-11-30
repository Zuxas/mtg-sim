"""#134: simulated matchups against real Pro Tour results.

Every pair in data/pt_sos_2026.json with 30+ real matches is simulated
(N games, fixed seed, default engine) and turned into a best-of-three
match rate assuming independent games: p*p*(3 - 2p). The gap to the PT
match rate is recorded in tests/calibration_pt_baseline.json.

The sim is far from the PT numbers today, so this cannot be a pass/fail
band yet. It fails when a pair's gap grows by more than TOLERANCE points
over its recorded gap, so calibration can improve but not quietly get
worse. After an improvement, run --update to lock it in.

Run: python tests/test_calibration_pt.py            (check)
     python tests/test_calibration_pt.py --update   (rewrite the baseline)
"""
import contextlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
BASELINE = os.path.join(ROOT, "tests", "calibration_pt_baseline.json")
N, SEED, MIN_REAL, TOLERANCE = 400, 7, 30, 6.0   # 400 games: about +/-5 points
KEYS = {
    "Izzet Prowess": "izzetprowessstandard",
    "Mono-Green Landfall": "monogreenlandfall",
    "Izzet Spellementals": "izzetspellementals",
    "Izzet Lessons": "izzetlessons",
    "Selesnya Landfall": "selesnyalandfall",
}


def real_pairs():
    """[(deck a, deck b, PT match win % for a, real matches)], each pair once."""
    path = os.path.join(ROOT, "data", "pt_sos_2026.json")
    table = json.load(open(path, encoding="utf-8"))["official_matchup_matrix"]["matchups"]
    out = []
    for a in sorted(KEYS):
        for b in sorted(KEYS):
            cell = table.get(a, {}).get(b)
            if a < b and cell and cell[1] + cell[2] >= MIN_REAL:
                out.append((a, b, cell[0], cell[1] + cell[2]))
    return out


def measure():
    """{"A vs B": {"sim_game", "sim_match", "pt_match", "real_n", "gap"}}."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class
    from data.deck import load_deck_from_file
    from engine.match_runner import run_match_set
    out = {}
    for a, b, pt, n in real_pairs():
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            decks = [load_deck_from_file(os.path.join(ROOT, APL_REGISTRY[KEYS[d]][2]))[0] for d in (a, b)]
            apls = [_load_class(*MATCH_APL_REGISTRY[KEYS[d]])() for d in (a, b)]
            p = run_match_set(apls[0], decks[0], apls[1], decks[1], n=N, seed=SEED).a_wins / N
        match = 100 * p * p * (3 - 2 * p)
        out[f"{a} vs {b}"] = {"sim_game": round(100 * p, 1), "sim_match": round(match, 1),
                              "pt_match": pt, "real_n": n, "gap": round(match - pt, 1)}
    return out


def worse(now):
    known = json.load(open(BASELINE, encoding="utf-8"))
    return {k: {"gap_now": v["gap"], "gap_recorded": known[k]["gap"]}
            for k, v in now.items()
            if k not in known or abs(v["gap"]) > abs(known[k]["gap"]) + TOLERANCE}


def test_calibration_did_not_get_worse():
    bad = worse(measure())
    assert not bad, f"sim moved further from the Pro Tour result: {bad}"


if __name__ == "__main__":
    now = measure()
    if "--update" in sys.argv:
        with open(BASELINE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(now, f, indent=1, sort_keys=True)
            f.write("\n")
    else:
        bad = worse(now)
        assert not bad, f"sim moved further from the Pro Tour result: {bad}"
    for k, v in now.items():
        print(f"{k}: sim {v['sim_match']} vs PT {v['pt_match']} (n={v['real_n']}), gap {v['gap']:+}")
    print("mean absolute gap: %.1f" % (sum(abs(v["gap"]) for v in now.values()) / len(now)))
