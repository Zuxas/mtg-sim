"""Pilot fault finder: what does each pilot leave undone?

Step 1 of docs/PILOT-GOAL.md. Every match pilot with a deck file plays N games against an
opponent that does nothing, and after each of its turns the script asks:

  idle card     a card it could have cast at sorcery speed with the mana it had left
  skipped land  a land in hand and no land played this turn
  never cast    a card that was drawn and never left the hand all game
  missed lethal its untapped creatures had lethal on an empty board and it did not swing

Each "yes" is counted per deck and per card. A do-nothing opponent keeps the answers clean:
there is nothing to hold mana up for and nothing to block, so a card left in hand with the
mana to cast it is a pilot fault, not a judgement call. Instants and flash cards are left
out of "idle" (holding them is normal) but not out of "never cast".

Against a real opponent (--opponent KEY) one more question can be asked:

  held removal  at the end of the opponent's turn: a removal spell in hand, a creature on
                the other side to aim it at, the mana to cast it, and it stayed in hand

Run:  python scripts/pilot_faults.py                 all decks, 60 games each -> docs/pilot-faults.md
      python scripts/pilot_faults.py --opponent borosenergypostban   -> docs/pilot-faults-vs-borosenergypostban.md
      python scripts/pilot_faults.py amulettitan     one or more registry keys, printed
      python scripts/pilot_faults.py --games 200 --workers 6
"""
import collections
import contextlib
import io
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

SEED = 6100
MIN_TURNS = 12        # a card needs this many turns in hand before its idle share is reported
MIN_GAMES = 8         # ... and this many games drawn before "never cast" is reported


def decks():
    """[(registry key, module, class, deck file)], one per (pilot class, deck file)."""
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY
    out, seen = [], set()
    for key, (module, cls) in sorted(MATCH_APL_REGISTRY.items()):
        deck = (APL_REGISTRY.get(key) or (None, None, None))[2]
        if not (isinstance(deck, str) and deck.endswith(".txt")) or (cls, deck) in seen:
            continue
        seen.add((cls, deck))
        out.append((key, module, cls, deck))
    return out


def _sorcery_speed(card):
    tl = (card.type_line or "").lower()
    if "instant" in tl or "flash" in (card.oracle_text or "").lower():
        return False
    cost = (card.mana_cost or "").lower()
    return bool(cost) and "{x}" not in cost          # no cost (Living End) cannot be cast


_TARGETS = ("target creature", "target permanent", "target nonland", "target artifact",
            "target enchantment", "target planeswalker", "counter target", "target spell",
            "target player discards", "target player reveals", "target opponent", "each opponent",
            "each creature",
            "nonbasic lands are")


_REMOVAL = ("target creature", "target permanent", "target nonland permanent",
            "target creature or planeswalker", "target artifact or creature")


def is_removal(card):
    """Can be aimed at an opposing creature (and is not an aura or a pump spell)."""
    text = (card.oracle_text or "").lower()
    from data.card import Tag
    if card.has(Tag.CREATURE) or "creature you control" in text or "permanent you control" in text \
            or "creature card" in text:
        return False                              # a body, or a spell for our own side
    if not any(t in text for t in _REMOVAL):
        return False
    return any(w in text for w in ("destroy", "exile", "damage", "-x/-x", "gets -", "return target", "sacrifice"))


def needs_opponent(card):
    """Removal, counterspells, discard, hate: nothing to do against an empty board. Their
    lines are listed apart; they need the audit against a real opponent (not built yet)."""
    text = (card.oracle_text or "").lower()
    if not (card.mana_cost or ""):
        return True               # no mana cost (Living End): cannot be cast from hand at all
    return any(t in text for t in _TARGETS)


def audit(job):
    """Play one deck; return its fault counts."""
    key, module, cls, deck, n = job[:5]
    opponent = job[5] if len(job) > 5 else None
    from apl import _load_class
    from apl.match_apl import MatchAPL
    from data.card import Tag
    from data.deck import load_deck_from_file
    from engine.match_engine import run_match
    from engine.match_state import safe_power

    res = {"key": key, "deck": deck, "games": n, "wins": 0, "kill_turns": [], "turns": 0,
           "land_turns": 0, "land_skipped": 0, "missed_lethal": 0,
           "hand_turns": collections.Counter(), "idle_turns": collections.Counter(),
           "drawn_games": collections.Counter(), "never_cast_games": collections.Counter(),
           "reactive": set(), "opponent": opponent,
           "removal_turns": collections.Counter(), "removal_idle": collections.Counter()}
    game = {}

    class Passive(MatchAPL):
        def keep(self, hand, mulligans, on_play): return True
        def bottom(self, hand, n): return hand[:n]
        def main_phase(self, gs): pass
        def main_phase_match(self, gs, opponent): pass
        def main_phase2(self, gs): pass
        def declare_attackers(self, gs, opponent): return []
        def declare_blockers(self, gs, opponent, attackers): return {}

        def end_step_actions(self, gs, them):
            """The audited player's end step: `them` is its game state."""
            end_audit(them, gs)

    def end_audit(them, other):
        if True:
            res["turns"] += 1
            lands_in_hand = [c for c in them.zones.hand if c.is_land()]
            if lands_in_hand:
                res["land_turns"] += 1
                if not getattr(them, "land_played", False):
                    res["land_skipped"] += 1
            untapped = sum(1 for c in them.zones.battlefield
                           if c.is_land() and not getattr(c, "tapped", False))
            have = them.mana_pool.total() + untapped
            # A card has left the hand when the copy seen at an earlier end step is gone.
            # (Looking for its name in play or in the graveyard missed cards that go back to
            # the library, like Green Sun's Zenith, and plotted or suspended cards.)
            now = {id(c): c.name for c in them.zones.hand}
            game["left"] |= {name for cid, name in game["held"].items() if cid not in now}
            game["held"].update(now)
            legends_out = {c.name for c in them.zones.battlefield
                           if "legendary" in (c.type_line or "").lower()}
            for c in them.zones.hand:
                if c.is_land():
                    continue
                game["seen"][c.name] += 1
                if needs_opponent(c):
                    res["reactive"].add(c.name)
                if c.name in legends_out:
                    continue                      # a second copy of a legend in play
                res["hand_turns"][c.name] += 1
                cost = int(getattr(c, "cmc", 0) or 0)
                if not _sorcery_speed(c) or cost > have:
                    continue
                if untapped == 0 and not them.mana_pool.can_cast(c.mana_cost, c.cmc):
                    continue                      # the colours left do not pay for it
                res["idle_turns"][c.name] += 1

    def removal_audit(them, other):
        """The END of the opponent's turn: removal is often an instant held for their turn,
        so the question is whether a whole turn cycle went by with it unused."""
        untapped = sum(1 for c in them.zones.battlefield if c.is_land() and not c.tapped)
        have = untapped + them.mana_pool.total()
        targets = [t for t in other.zones.battlefield if t.has(Tag.CREATURE) and not t.is_land()]
        for c in them.zones.hand:
            if c.is_land() or not is_removal(c) or not targets:
                continue
            res["removal_turns"][c.name] += 1
            if int(getattr(c, "cmc", 0) or 0) <= have:
                res["removal_idle"][c.name] += 1

    try:
        with contextlib.redirect_stdout(io.StringIO()):
            main, _sb = load_deck_from_file(os.path.join(ROOT, deck))
            pilot = _load_class(module, cls)()
            swing = pilot.declare_attackers           # bound: the hooks go on this one
                                                      # pilot object, never on its class

            def watched(gs, opp):
                attackers = swing(gs, opp) or []
                ready = [c for c in gs.zones.battlefield
                         if c.has(Tag.CREATURE) and not c.is_land()
                         and not getattr(c, "summoning_sickness", False)
                         and not getattr(c, "tapped", False)]
                if (sum(max(0, safe_power(c)) for c in ready) >= opp.life
                        and sum(max(0, safe_power(c)) for c in attackers) < opp.life):
                    res["missed_lethal"] += 1
                return attackers

            if opponent:
                from apl import APL_REGISTRY, get_match_apl
                other_pilot = get_match_apl(opponent)
                other_deck, _ = load_deck_from_file(os.path.join(ROOT, APL_REGISTRY[opponent][2]))
                theirs = other_pilot.end_step_actions

                def their_end_step(gs, them):
                    end_audit(them, gs)               # our end step, seen from their side
                    return theirs(gs, them)

                other_pilot.end_step_actions = their_end_step
                ours = pilot.end_step_actions

                def our_end_step(gs, them):               # their end step, seen from our side
                    out = ours(gs, them)
                    removal_audit(gs, them)
                    return out

                pilot.end_step_actions = our_end_step
            else:
                pilot.declare_attackers = watched         # lethal is only clear on an empty board
                other_pilot, other_deck = Passive(), main
            for i in range(n):
                game["seen"], game["left"], game["held"] = collections.Counter(), set(), {}
                r = run_match(pilot, main, other_pilot, other_deck, seed=SEED + i, on_play=(i % 2 == 0))
                if r.winner == "a":
                    res["wins"] += 1
                    res["kill_turns"].append(r.kill_turn)
                for name, turns_held in game["seen"].items():
                    if turns_held < 3:
                        continue                  # drawn late: no fair chance to cast it
                    res["drawn_games"][name] += 1
                    if name not in game["left"]:
                        res["never_cast_games"][name] += 1
    except Exception as e:                        # a crash is a finding too
        res["error"] = f"{type(e).__name__}: {e}"[:160]
    for k in ("hand_turns", "idle_turns", "drawn_games", "never_cast_games", "removal_turns", "removal_idle"):
        res[k] = dict(res[k])
    res["reactive"] = sorted(res["reactive"])
    return res


def findings(r, reactive=False):
    """[(score, text)] for one deck, worst first. The score is turns or games lost to the
    fault. reactive=True gives the cards that need an opponent instead (see needs_opponent)."""
    out = []
    if r.get("error"):
        return [] if reactive else [(10 ** 6, "CRASH " + r["error"])]
    apart = set(r.get("reactive", []))
    if reactive:
        for name, games in r["drawn_games"].items():
            never = r["never_cast_games"].get(name, 0)
            if name in apart and games >= MIN_GAMES and never / games >= 0.5:
                out.append((never, f"{name}: held for three turns or more in {games} games, never left the hand in {never}"))
        return sorted(out, reverse=True)
    for name in apart:
        r["hand_turns"].pop(name, None)
        r["drawn_games"].pop(name, None)
    for name, turns in r["hand_turns"].items():
        idle = r["idle_turns"].get(name, 0)
        if turns >= MIN_TURNS and idle / turns >= 0.25:
            out.append((idle, f"{name}: castable and left in hand on {100 * idle // turns}% of its turns in hand ({idle} of {turns})"))
    for name, games in r["drawn_games"].items():
        never = r["never_cast_games"].get(name, 0)
        if games >= MIN_GAMES and never / games >= 0.5:
            out.append((never * 3, f"{name}: held for three turns or more in {games} games, never left the hand in {never}"))
    for name, turns in r.get("removal_turns", {}).items():
        idle = r["removal_idle"].get(name, 0)
        if turns >= MIN_TURNS and idle / turns >= 0.4:
            out.append((idle * 2, f"{name}: a creature to aim at and the mana, left in hand on {100 * idle // turns}% of such turns ({idle} of {turns})"))
    if r["land_turns"] >= 20 and r["land_skipped"] / r["land_turns"] >= 0.15:
        out.append((r["land_skipped"], f"land in hand and none played on {100 * r['land_skipped'] // r['land_turns']}% of such turns ({r['land_skipped']} of {r['land_turns']})"))
    if r["missed_lethal"]:
        out.append((r["missed_lethal"] * 5, f"lethal on an empty board not attacked for: {r['missed_lethal']} times"))
    return sorted(out, reverse=True)


def report(results):
    vs = results[0].get("opponent") if results else None
    lines = ["# Pilot faults" + (f" against {vs}" if vs else ""), "",
             ("What each pilot leaves undone against a real opponent "
              f"(`python scripts/pilot_faults.py --opponent {vs}`). Cards held against a real opponent can be "
              "held for a reason; the lines to trust most are the removal ones." if vs else
              "What each pilot leaves undone against an opponent that does nothing "
              "(`python scripts/pilot_faults.py`; see the script for what each line means)."),
             "Worst decks first. A deck with no lines had none of the faults the script looks for.", ""]
    rows = []
    for r in results:
        f = findings(dict(r, hand_turns=dict(r["hand_turns"]), drawn_games=dict(r["drawn_games"])))
        rows.append((sum(s for s, _ in f), r, f))
    rows.sort(key=lambda x: -x[0])
    clean = [r["key"] for score, r, f in rows if not f]
    for score, r, f in rows:
        if not f:
            continue
        kt = (sum(r["kill_turns"]) / len(r["kill_turns"])) if r["kill_turns"] else 0
        if vs:                                    # only the removal lines are clean against a real opponent
            f = [x for x in f if "to aim at" in x[1] or "CRASH" in x[1] or "land in hand" in x[1]]
            if not f:
                clean.append(r["key"])
                continue
        lines.append(f"## {r['key']}  ({r['deck']})")
        lines.append(f"wins {r['wins']} of {r['games']}, kill turn {kt:.1f}")
        lines.append("")
        lines += [f"- {text}" for _, text in f[:10]]
        held = findings(dict(r, hand_turns=dict(r["hand_turns"]), drawn_games=dict(r["drawn_games"])), reactive=True)
        if held:
            lines.append("- needs an opponent to judge (removal, counterspells, hate): "
                         + ", ".join(t.split(":")[0] for _, t in held[:8]))
        lines.append("")
    lines.append(f"## No faults found ({len(clean)} decks)")
    lines.append("")
    lines.append(", ".join(clean))
    lines.append("")
    return "\n".join(lines)


def main(argv):
    n, workers, keys, opponent = 60, 6, [], None
    it = iter(argv)
    for a in it:
        if a == "--games":
            n = int(next(it))
        elif a == "--opponent":
            opponent = next(it)
        elif a == "--workers":
            workers = int(next(it))
        else:
            keys.append(a)
    with contextlib.redirect_stdout(io.StringIO()):
        todo = [d for d in decks() if not keys or d[0] in keys]
    jobs = [d + (n, opponent) for d in todo]
    if len(jobs) <= 2:
        results = [audit(j) for j in jobs]
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(audit, jobs))
    text = report(results)
    if keys:
        print(text)
    else:
        stem = "pilot-faults" + (f"-vs-{opponent}" if opponent else "")
        with open(os.path.join(ROOT, "docs", stem + ".md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        with open(os.path.join(ROOT, "docs", stem + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(results, f, indent=0, sort_keys=True)
        faulty = sum(1 for r in results
                     if findings(dict(r, hand_turns=dict(r["hand_turns"]), drawn_games=dict(r["drawn_games"]))))
        print(f"decks: {len(results)}  with faults: {faulty}  -> docs/{stem}.md")


if __name__ == "__main__":
    main(sys.argv[1:])
