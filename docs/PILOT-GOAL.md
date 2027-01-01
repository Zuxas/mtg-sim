# Where the pilot is going

Recorded 2026-12-31 from the owner's own words, so that later sessions build toward them.
The same text, with the measurable items above it, is in the meta-analyzer repo's `GOAL.md`.

## The goal

A virtual top-level player ("a virtual Reid Duke"): "the deck can be insane but if the pilot
sucks they are still going to lose."

One pilot, four uses:

1. **It plays any deck.** "Needs to be able to pick up any deck and play it." Not a pilot written
   by hand per deck. The bar is a top-level competitor.
2. **The owner plays practice games against it.** "I want the top level competitor .. so I can
   play practice games against it eventually."
3. **It reviews his replays.** "Go back through my replay and point out this is where you won
   or lost."
4. **It coaches live.** "One day the app can watch me play and basically backseat gaming: here
   you're going to do X, target Y, draw cards with Z, attack with A and B, leave C to block,
   hold up this mana and that mana."

## Build order

1. **Fault finder.** After every turn of a simulated game (and of a stored replay): mana left
   with a castable card in hand, a land drop skipped, a card held many turns, a lethal attack
   not made, life paid for nothing. Run over every deck. Replaces reading slow games by eye
   (`docs/pilot-calibration-2026-12-31.md` lists what that method found in one night: each
   of those would be one line in a fault report).
2. **Engine foundation.** The engine lists every legal play from any position and copies a
   game cheaply. Today the pilots call card effects directly (`apl/*_match.py`), so there is
   no list of legal plays to choose from or to offer a human. All four uses need this.
   Card effects that are simplified (see "Known gaps" in each pilot's docstring, and the
   `ponytail:` comments) are made exact for the decks the owner plays.
3. **General pilot.** Chooses by trying the legal plays and playing forward. Measured deck by
   deck against the hand-written pilots and against recorded results until it beats them.
4. **Practice table.** The owner against the pilot, any two lists, best-of-three with
   sideboards (`engine/bo3_match.py` already plays best-of-three with sideboard plans).
5. **Replay review.** Load a position from a stored replay (the meta-analyzer keeps them turn
   by turn), compare what was played with the alternatives, name the turn the game turned.
6. **Live coaching.** The same from the live game log, in seconds. Last because it is the
   hardest: the opponent's hand is hidden and has to be inferred.

## Notes for whoever builds it

- "Perfect" cannot be measured. "Better than last round" can: keep scoring against recorded
  results and against the hand-written pilots, and say which numbers are low trust.
- Combo decks with long fixed lines (Amulet Titan, Ruby Storm, Goryo's) will need deck
  knowledge on top of a general pilot at first.
- Recorded head-to-head results since the 2026-11-30 bans barely exist yet, so post-ban
  numbers cannot be scored; the 19 pre-ban pairings are the yardstick (gap 12.1 on
  2026-12-31).
- Live advice during a tournament is outside assistance, and on Arena or MTGO ladder it may
  be against their terms. Check the current wording before it is used on a live account.
- Every push that changes a pilot file runs the card-text check with the local model on the
  owner's PC (up to 40 minutes of GPU each). Commit locally and push in batches.
