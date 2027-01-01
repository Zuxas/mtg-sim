"""Which of a pilot's own rules earn their place?

A hand-written pilot overrides some of the base pilot's rules (how to attack, how to block,
what to keep, when to hold mana). This plays the same games with one of those overrides
swapped back to the base rule. If the base rule wins more, the pilot's own rule is a fault.

    python scripts/pilot_ablate.py DECK_KEY [--games 300] [--opponents KEY,KEY,...]

Found on its first run: Boros Energy's own blocking rule (chump with every token) lost six
points against Izzet Prowess to the shared rule.

Read the table across the whole row: one matchup moving three points is noise at 300 games
(one sigma about 2.9 for each cell; the cells of a column share seeds, which helps).
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

RULES = ("declare_attackers", "declare_blockers", "pre_combat_instant", "post_attackers_instant",
         "reserve_mana", "respond_to_spell", "end_step_actions")
DEFAULT_OPPONENTS = ("borosenergypostban", "izzetprowesspostban", "esperblinkpostban", "izzetaffinitypostban")
SEED = 77000


def variants(cls):
    """[(label, class)]: the pilot as written, then one class per own rule swapped for the
    rule of the first base class that defines it."""
    from apl.aware_match_apl import AwareMatchAPL
    from apl.match_apl import MatchAPL
    parent = AwareMatchAPL if issubclass(cls, AwareMatchAPL) else MatchAPL
    out = [("as written", cls)]
    for rule in RULES:
        own = next((c for c in cls.__mro__ if rule in vars(c)), None)
        if own is None or own in parent.__mro__:
            continue                                   # the pilot does not override it
        base = getattr(parent, rule, None)
        if base is None or getattr(base, "__isabstractmethod__", False):
            continue
        out.append(("base " + rule, type("Base_" + rule, (cls,), {rule: base})))
    return out


def run(deck, opponents, games):
    from apl import APL_REGISTRY, get_match_apl
    from data.deck import load_deck_from_file
    from engine.match_engine import run_match
    with contextlib.redirect_stdout(io.StringIO()):
        mine = load_deck_from_file(os.path.join(ROOT, APL_REGISTRY[deck][2]))[0]
        theirs = {k: load_deck_from_file(os.path.join(ROOT, APL_REGISTRY[k][2]))[0] for k in opponents}
        cls = type(get_match_apl(deck))
    rows = []
    for label, v in variants(cls):
        row = []
        for k in opponents:
            wins = 0
            with contextlib.redirect_stdout(io.StringIO()):
                pilot, opp = v(), get_match_apl(k)
                pilot.registry_key = deck
                for i in range(games):
                    try:
                        wins += run_match(pilot, mine, opp, theirs[k], seed=SEED + i, on_play=(i % 2 == 0)).winner == 'a'
                    except Exception:
                        pass
            row.append(100.0 * wins / games)
        rows.append((label, row))
    return rows


def report(deck, opponents, games, rows):
    lines = ["%s, %d games a cell, same seeds down each column" % (deck, games),
             "%-30s" % "" + "".join("%-22s" % k[:21] for k in opponents) + "mean"]
    written = sum(rows[0][1]) / len(opponents)
    for label, row in rows:
        mean = sum(row) / len(row)
        flag = ""
        if label != "as written" and mean - written >= 2.0:
            flag = "   <- the base rule wins more: look at the pilot's own"
        lines.append("%-30s" % label + "".join("%-22.1f" % x for x in row) + "%.1f%s" % (mean, flag))
    return "\n".join(lines)


def main(argv):
    games, opponents, decks = 300, list(DEFAULT_OPPONENTS), []
    it = iter(argv)
    for a in it:
        if a == "--games":
            games = int(next(it))
        elif a == "--opponents":
            opponents = next(it).split(",")
        else:
            decks.append(a)
    if not decks:
        print(__doc__)
        return 2
    for deck in decks:
        opps = [k for k in opponents if k != deck]
        print(report(deck, opps, games, run(deck, opps, games)))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
