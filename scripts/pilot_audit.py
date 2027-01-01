"""
scripts/pilot_audit.py -- does each match pilot actually play its deck?

For every deck with a registered match pilot and a deck file, play games against one
fixed opponent and report:

  mull   average mulligans per game (a pilot whose keep() looks for cards the deck
         does not contain mulligans to four every game)
  held   share of the cards it drew that were still in hand when the game ended
  dead   cards that were in hand at the end at least 80% of the times they were drawn
         (the pilot never plays them)

A pilot that is a proxy for another deck shows up at once: high mull, long dead list.

Usage:
    python scripts/pilot_audit.py [--format modern] [--games 200] [--opp borosenergy]
                                  [--only key1,key2] [--out data/pilot_audit.csv]
"""
import argparse
import contextlib
import csv
import io
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEAD_SHARE = 0.80
MIN_DRAWN = 15


def audit_pilot(key, deck_file, opp_key, opp_file, games, seed_base=7000):
    """Return {mull, held, win, dead: [(card, copies, drawn, held_share)], games} or {"error": str}."""
    import engine.match_engine as me
    from apl import get_match_apl
    from data.deck import load_deck_from_file

    last = {}

    class _Spy(me.MatchGameState):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            last["mgs"] = self

    real_cls = me.MatchGameState
    me.MatchGameState = _Spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            deck, pilot = load_deck_from_file(deck_file)[0], get_match_apl(key)
            opp_deck, opp = load_deck_from_file(opp_file)[0], get_match_apl(opp_key)
        if pilot is None or opp is None:
            return {"error": "no pilot"}
        copies = Counter(c.name for c in deck if not c.is_land())
        drawn, held = Counter(), Counter()
        mull = wins = played = 0
        for i in range(games):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    r = me.run_match(pilot, deck, opp, opp_deck, seed=seed_base + i, on_play=(i % 2 == 0))
            except Exception as e:           # a crash is a finding too, not a reason to stop
                last_err = "%s: %s" % (type(e).__name__, str(e)[:80])
                continue
            played += 1
            mull += r.mulligans_a
            wins += 1 if r.winner == "a" else 0
            z = last["mgs"].gs_a.zones
            in_lib = Counter(c.name for c in z.library)
            in_hand = Counter(c.name for c in z.hand)
            for name, n in copies.items():
                d = n - in_lib.get(name, 0)
                drawn[name] += d
                held[name] += min(in_hand.get(name, 0), d)
        if not played:
            return {"error": "every game crashed (%s)" % last_err}
        dead = sorted(((n, copies[n], drawn[n], held[n] / drawn[n]) for n in copies
                       if drawn[n] >= MIN_DRAWN and held[n] / drawn[n] >= DEAD_SHARE),
                      key=lambda x: -x[3])
        total = sum(drawn.values())
        return {"mull": mull / played, "held": sum(held.values()) / total if total else 0.0,
                "win": wins / played, "dead": dead, "games": played, "class": type(pilot).__name__}
    finally:
        me.MatchGameState = real_cls


def decks_for(fmt):
    """[(key, deck_file)] for match pilots whose deck file name ends in _<fmt>.txt, one per file."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY
    seen, out = set(), []
    for key in sorted(MATCH_APL_REGISTRY):
        e = APL_REGISTRY.get(key)
        f = e[2] if isinstance(e, tuple) and len(e) >= 3 else None
        if f and f.endswith("_%s.txt" % fmt) and os.path.exists(f) and f not in seen:
            seen.add(f)
            out.append((key, f))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="modern")
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--opp", default="borosenergy")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from apl import APL_REGISTRY
    opp_file = APL_REGISTRY[a.opp][2]
    todo = decks_for(a.format)
    if a.only:
        want = set(a.only.split(","))
        todo = [t for t in todo if t[0] in want]
    rows = []
    for key, f in todo:
        r = audit_pilot(key, f, a.opp, opp_file, a.games)
        r.update(key=key, deck=f)
        rows.append(r)
        if "error" in r:
            print("%-26s ERROR %s" % (key, r["error"]), flush=True)
            continue
        dead = "; ".join("%dx %s %d%%" % (c, n, round(100 * s)) for n, c, d, s in r["dead"])
        print("%-26s mull %.2f  held %2d%%  win %2d%%  %-28s dead: %s"
              % (key, r["mull"], round(100 * r["held"]), round(100 * r["win"]), r["class"], dead or "-"), flush=True)
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["key", "deck", "pilot_class", "games", "mulligans", "held_share", "win_share", "dead_cards"])
            for r in rows:
                if "error" in r:
                    w.writerow([r["key"], r["deck"], "", 0, "", "", "", "ERROR " + r["error"]])
                else:
                    w.writerow([r["key"], r["deck"], r["class"], r["games"], "%.2f" % r["mull"], "%.3f" % r["held"],
                                "%.3f" % r["win"], "; ".join("%dx %s" % (c, n) for n, c, d, s in r["dead"])])
    return rows


if __name__ == "__main__":
    main()
