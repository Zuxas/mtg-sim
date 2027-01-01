"""Win-rate curve for the positions of one game.

    python scripts/win_curve.py positions.json --a DECK_KEY --b DECK_KEY [--viewer a] [--playouts 60]

positions.json: a list of positions (engine/position.py) in game order, or
{"positions": [...]}. Prints JSON: {"curve": [{"turn", "to_play", "win_rate"}...],
"skipped": [names the card database did not know], "biggest_drop": {...}}.
Deck keys are registry keys (apl/__init__.py); seat a and seat b are the seats in the
positions. Nothing is printed but the JSON, so another program can read it.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(argv):
    args = {"--viewer": "a", "--playouts": "60"}
    path, it = None, iter(argv)
    for a in it:
        if a.startswith("--"):
            args[a] = next(it)
        else:
            path = a
    if not path or "--a" not in args or "--b" not in args:
        print(__doc__)
        return 2
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        from engine.advice import win_curve
    data = json.load(open(path, encoding="utf-8"))
    positions = data["positions"] if isinstance(data, dict) else data
    skipped = []
    curve = win_curve(positions, args["--a"], args["--b"], args["--viewer"],
                      int(args["--playouts"]), strict=False, skipped=skipped)
    rows = [{"turn": t, "to_play": who, "win_rate": round(w, 3)} for t, who, w in curve]
    drop = None
    for before, after in zip(rows, rows[1:]):
        d = after["win_rate"] - before["win_rate"]
        if drop is None or d < drop["change"]:
            drop = {"from_turn": before["turn"], "to_turn": after["turn"],
                    "from_to_play": before["to_play"], "to_to_play": after["to_play"], "change": round(d, 3)}
    print(json.dumps({"curve": rows, "skipped": sorted(set(skipped)), "biggest_drop": drop}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
