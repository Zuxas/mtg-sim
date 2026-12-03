# Spec: the Bo3 match runner reads sideboard plans from the pilots (#128)

Status: PROPOSED, 2026-12-03. Not built.

## Goal

When two match pilots play a best-of-three through `engine.bo3_match.run_bo3`, games 2
and 3 are played with each pilot's own sideboard plan for that opponent, without the
caller having to pass one.

## What exists today

- `MatchAPL.ARCHETYPE` (aggro, midrange, control, combo, ramp, tempo): set on 41 match pilots.
- `MatchAPL.SB_PLANS`: plans keyed by the **opponent's** `ARCHETYPE`. 36 pilots have one.
  Keys used: control 36, combo 36, aggro 35, tempo 34, ramp 33, midrange 6.
- `MATCHUP_SB_PLANS`: plans keyed by the **opponent's registry name**. 2 pilots
  (Izzet Looting, Tokyo Prowess). More specific than `SB_PLANS`.
- `MatchAPL.sb_plan_for(opp_archetype)` returns the `SB_PLANS` entry. Its only caller
  is `scripts/calibrate_matrix.py`.
- `run_bo3(..., sb_plan_a=None, sb_plan_b=None)` sideboards only when the caller passes
  a plan. `run_bo3_set`, `engine/bo3_variant.py` and `api/sim_api.py` do not ask the
  pilot, so those paths play three pre-board games unless a Team Resolve plan exists.
- `bo3_gauntlet.py` does not use `run_bo3` at all. It uses `engine/bo3.py` (a goldfish
  race plus the playbook HTML) and is out of scope here.

Card lists come in two shapes, in both dicts:

| Shape | Sides | Example |
|---|---|---|
| `"N Card Name"` strings | 220 | `['2 Negate', '2 Spell Pierce']` |
| one entry per copy, bare names or module constants | about 200 | `[VOICE, VOICE, VOICE, VOICE, 'Ajani, Outland Chaperone']` |

`engine.sideboard.parse_sb_string` reads only the first shape. An entry with no leading
number is dropped, so every plan in the second shape is a no-op today.

## Design

1. **One lookup, on the pilot.** `MatchAPL.sb_plan_for(opp)` takes the opposing pilot
   (not a string) and returns `(in, out)` or `None`, trying in order:
   `MATCHUP_SB_PLANS[opp registry key]`, then `SB_PLANS[opp.ARCHETYPE]`.
   A string argument keeps working (treated as an archetype) so `calibrate_matrix.py`
   does not change.
2. **One card-list shape.** A helper in `engine/sideboard.py` turns either shape into
   `["N Name", ...]` (count repeated names), so `apply_sideboard_plan` is unchanged.
3. **`run_bo3` asks the pilots.** When `sb_plan_a` is `None`, use
   `apl_a.sb_plan_for(apl_b)`; same for B. An explicit plan from the caller still wins,
   and `sb_plan_a=()` means "do not sideboard".
4. **Count what was skipped.** `apply_sideboard_plan` already warns when a card is not
   in the sideboard or the main deck. Return the number of skipped swaps too, total it on
   `Bo3MatchResult`, and print it in the set summary, so a broken plan shows in the output.
5. **Audit in CI.** Extend `scripts/audit_sb_plans.py` from `MATCHUP_SB_PLANS` to
   `SB_PLANS`: IN cards are in the sideboard, OUT cards are in the main deck, IN count
   equals OUT count. Start as a baseline that can only shrink (as with the banned-card
   check), because 181 of 215 plans fail today.

## Order of work

| Step | Files | Review |
|---|---|---|
| 1. helper + lookup + `run_bo3` default + skipped-swap count, with tests | `engine/sideboard.py`, `engine/bo3_match.py`, `apl/match_apl.py` | Claude + Tom; no `*_match.py` pilot file changes, so no Oracle gate |
| 2. audit covers `SB_PLANS`, baseline in CI | `scripts/audit_sb_plans.py`, CI | Claude + Tom |
| 3. fix the plans, most-played decks first | `apl/*_match.py` | Oracle gate (GPU) per PR |

## Validation

- Unit: a pilot with `SB_PLANS` in each shape; `run_bo3` with no plan passed plays game 2
  with the swapped list (assert on the deck handed to `run_match`); explicit plan wins;
  `()` disables; skipped swaps are counted.
- Numbers: Bo3 results for Standard pairs will move after step 1, because about half the
  plans (the repeated-name shape) start applying. Record before and after for the six
  calibration pairs. A plan that names cards the deck does not have keeps being skipped
  and is now counted.

## Stop conditions

- Any best-of-one number changes: stop, the change leaked outside Bo3.
- A plan makes a deck that is not 60 cards: do not apply it, count it as skipped.

## Not in scope

- `engine/bo3.py` / `bo3_gauntlet.py` (goldfish-race Bo3).
- Rewriting the 181 broken plans (step 3, separate PRs).
