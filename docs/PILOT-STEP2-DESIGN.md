# Pilot build, step 2: a game that can be copied and continued

Step 2 of `docs/PILOT-GOAL.md`. Written 2027-01-01 from measurements on the worktree, before
any code. Status: 2a-2c built and measured; main-phase search (2d) is next.

## Why this step

Every pilot today is a hand-written script per deck. The fault finder (step 1) finds what a
script leaves undone, and each fix is one more hand-written rule. That gets a deck from bad to
decent; it does not get any deck to top level, and it does not give the three uses the goal
names (practice opponent, replay review, live advice). All three need the same thing: from
any position, try the candidate plays and see which one wins more. That needs a game that can
be copied and played on from the copy.

## What was measured

Boros Energy against Esper Blink, both players' states taken at an end step on turn 4:

| | cost |
|---|---|
| copy both players + both pilots, `pickle` round trip | 1.1 ms, 58 KB |
| the same with `copy.deepcopy` | 5.7 ms |
| one whole game, start to finish | about 10 ms (23,400 games in 39 s on 6 workers) |

So a copy is cheap and a playout to the end of the game from a mid-game copy is a few
milliseconds. 300 playouts for one decision is about 2 seconds on one core. That is fine
for review and for a practice game, and too slow for every decision of a 23,000-game round
robin, so search is something a pilot opts into with a budget, never the default.

Both `GameState` objects and both pilots pickle as one object graph today (each state points
at the other and at the pilots), with no custom code.

## What is in the way

1. **The match loop cannot be continued.** `engine/match_engine.py::_run_match` is one
   470-line function. Whose turn it is, the turn number, the mulligan counts and the opening
   hands live in its local variables. A copied state has nowhere to resume.
2. **No list of plays.** A pilot's `main_phase_match` does the whole main phase in one call.
   The engine can answer "can this be cast" and "which lands can be played" but nothing asks
   it for the set of things a player may do now.
3. **Many cards are resolved by the pilot, not the engine** (`resolved_by_pilot`). A general
   pilot can only cast what the engine's own handlers resolve correctly. The Standard handler
   audit says 89%; Modern is complete by count, unverified by behaviour.
4. **A copy knows too much.** It holds the opponent's real hand and both libraries in order.
   A search that plays out the copy as-is is cheating with perfect information.

## Plan, smallest slice first

### 2a. Continue a match from a turn boundary

Move the body of the per-player turn out of `_run_match` into `_play_turn(run, active)`,
where `run` is a small object holding what the locals hold now (`mgs`, both pilots,
`on_play`, mulligan counts, opening hands, turn number). `_run_match` becomes: build `run`,
loop `_play_turn`. Add `continue_match(run)` which plays on from `run`'s current turn and
player. No behaviour change.

Check: a golden file of results (winner, kill turn, both life totals, damage) for 40 games of
each of 12 pairs, written before the change, identical after it. And: copy a `run` at the
start of turn 4, continue both the original and the copy, same result.

### 2b. A hidden-information shuffle

`determinize(run, viewer)`: in a copy, shuffle the viewer's own library, and pool the
opponent's hand and library, shuffle, and deal the opponent's hand back to the same size.
Cards the viewer has seen (revealed by Thoughtseize and so on) are a later refinement.

Check: the multiset of cards in each zone is unchanged; the viewer's hand and everything on
the battlefield, in graveyards and in exile is untouched.

### 2c. Search one decision: attacks

The first decision to search is the attack, because the set of choices is small and closed
(subsets of the creatures that can attack) and needs no new engine code.

`SearchAttacks(pilot, playouts=N)` wraps any pilot. At `declare_attackers` it takes the
wrapped pilot's own attack plus up to 15 other subsets, and for each one: N times, copy the
run as it was at the start of this turn, determinize, replay this turn with that attack
forced, let both ordinary pilots finish the game. It returns the subset that won most.
(Replaying from the start of the turn, not from the attack step, is what lets 2a stop at
turn boundaries. ponytail: the main phase is replayed by the script, so the search sees the
same main phase each time only as far as the shuffle allows. Resume inside a turn when that
matters.)

Check, and this is the real test of the idea: the wrapped pilot beats the plain pilot of the
same deck by a margin outside noise over 300 games for at least two decks, or the slice is
reported as not working and the reason written here.

### 2d. Search the block, then the main phase

Blocks are the same shape as attacks. The main phase needs item 2 above, a list of plays:
land drops, each castable card (through the engine's own handlers only), pass. That is the
point where the general pilot starts to exist, and where item 3 (cards only a pilot resolves)
decides which decks it can play. Scope it after 2c has been measured.

## Result (2027-01-01)

2a, 2b, 2c and the block half of 2d are built, and the match loop is cut at the attack and
the block so a copy continues from inside the turn (the replay-the-turn shortcut in 2c was
not needed). The test in 2c passed. Same 300 games, 12 playouts a candidate, searching
pilot against the plain pilot of the same deck:

| deck (searching) | against | plain | searching |
|---|---|---|---|
| Boros Energy, attacks | Esper Blink | 59.0 | 65.0 |
| Boros Energy, attacks + blocks | Esper Blink | 59.0 | 64.7 |
| Domain Zoo, attacks + blocks | Izzet Prowess | 47.0 | 55.3 |
| Izzet Prowess, attacks + blocks | Boros Energy | 69.7 | 73.3 |
| Esper Blink, attacks + blocks | Boros Energy | 39.3 | 41.7 |

One-sigma of each number is 2.9, but the two columns play the same seeds. A searching game
takes about 1.5 s on one core against 10 ms for a plain one.

## What each use then needs on top

- Practice opponent: 2d plus a way to hand one side's decisions to a person.
- Replay review: load a position from a replay into a `run` (the meta-analyzer already has
  per-turn board reconstruction), search it, compare with what was played.
- Live advice: the same on a live position. Real-time advice is outside assistance at a
  tournament and may be against the client's terms; check before use on a live account.

## Not doing

- No neural network, no training run. Playouts with the existing scripts are the evaluator.
- No rewrite of the pilots. Scripts stay as the playout policy and the default.
- No search in bulk runs (round robin, calibration) until it is shown to help and a budget
  is chosen.
