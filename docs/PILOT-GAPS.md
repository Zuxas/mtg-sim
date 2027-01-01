# Pilot gaps: everything between today and a top-level pilot for any deck

Working list for `docs/PILOT-GOAL.md`. Started 2027-01-01. Worked top to bottom inside each
group; tick an item with the commit that closed it. Add gaps as they are found.

## A. The game itself is wrong or missing (engine)

- [ ] A1. Combat is not logged, so a lost game cannot be read back (who attacked, who blocked).
- [ ] A2. Spell-or-land cards always enter tapped as lands; the pay-3-life untapped choice is missing.
- [ ] A3. Mana colours are fixed when lands are tapped at the start of the main phase. A pilot
      that wants {B} for Fatal Push can be left holding {W}. Lands should be tapped per spell.
- [ ] A4. Unspent mana floats through the opponent's turn as a stand-in for untapped lands.
- [ ] A5. Revolt, delirium, threshold and similar "this turn" conditions are tracked by each
      pilot by hand, not by the engine.
- [ ] A6. Activated abilities have no general model (equipment, planeswalkers partly, creature
      lands partly, sacrifice outlets such as Goblin Bombardment).
- [ ] A7. Triggers go on no stack: they resolve at once and cannot be responded to.
- [ ] A8. Only one instant-speed window per phase for most decks (before combat, after
      attackers, end step). No responding to a spell with removal on its target.
- [ ] A9. Many cards are resolved by the pilot, not the engine (`resolved_by_pilot`); a
      general pilot cannot cast them. Count them per deck and move the common ones.
- [ ] A10. Cards a player has been shown (Thoughtseize) are not remembered as known.
- [ ] A11. Sideboarding: games two and three exist (`run_bo3`) but only some pilots have plans.
- [ ] A12. The engine draws on the global random generator; safe in processes, not threads.
- [ ] A13. Ensnaring Bridge, Blood Moon and other lock pieces are partly log-only.
- [ ] A14. Draw from an empty library only loses at the draw step.
- [ ] A15. A fetch land picks its land without looking at the hand: the any-deck pilot fetched a
      tapped three-colour land with no red on turn 1 holding Ragavan, and tapped lands on turn 4
      with spells to cast.
- [ ] A16. Alternative costs (warp, evoke, impending, kicker, plot) are known only to the pilots
      that use them. The any-deck pilot holds two Quantum Riddlers it could warp.
- [ ] A17. Nothing tells a pilot that a card is reactive: the any-deck pilot casts a counterspell
      in its own main phase with nothing to counter.

## B. The pilot cannot choose (search)

- [x] B1. Copy a game and continue it from a turn boundary (6c82ee6).
- [x] B2. Hide what the searching player cannot see in a copy (determinize) (23cae23).
- [x] B3. Search the attack (8ab735d). Same 300 games, searching vs plain pilot of the same deck:
      Energy vs Blink 65.0 vs 59.0; Zoo vs Prowess 55.3 vs 47.0 (with blocks); Prowess vs Energy
      73.3 vs 69.7 (with blocks); Blink vs Energy 41.7 vs 39.3 (with blocks). 12 playouts a candidate.
- [x] B4. Search the block (8ab735d).
- [ ] B5. Search the mulligan (keep or ship, by playing the hand out).
- [~] B6. A list of legal main-phase plays, and search over it. First version (8af1801): the
      any-deck pilot (`engine.search.any_deck_pilot`) searches which land, then cast this card /
      plain policy / stop, from inside the main phase. 120 games, 6 playouts, own script |
      generic | any-deck: Rakdos vs Energy 59.2 | 51.7 | 57.5; Prowess vs Energy 74.2 | 45.8 |
      52.5; Energy vs Prowess 32.5 | 35.8 | 39.2; Blink vs Prowess 57.5 | 32.5 | 37.5; Dimir vs
      Energy 29.2 | 21.7 | 26.7. Search wins back 3 to 7 points every time; the rest of the gap
      is A9, A15, A16, A17. Targets and modes are still the handlers' own choice.
- [ ] B7. Search removal targets and what to counter.
- [x] B8. Continue from inside a turn, at the attack and at the block (8ab735d). The main
      phase is still one block of pilot code: see B6.
- [ ] B9. Remember what the opponent has shown and play around it (known cards, open mana).
- [ ] B10. A budget: how many playouts per decision, and stop early when one play is clearly best.
- [ ] B11. Playouts use the scripted pilots, so a search is only as good as those scripts.

## C. Scripted pilots still play badly (the playout policy)

- [ ] C1. Esper Blink loses to Boros Energy far more than recorded (sim 38% post-ban game one,
      recorded 49% pre-ban): no plan to hold mana, Thoughtseize only on turns 1-2.
- [ ] C2. Dimir Midrange 47% against the field, low trust.
- [ ] C3. Azorius Chant 22% and Ruby Storm 21%: not playing their decks (Isochron Scepter and
      Day's Undoing left in hand; Storm holds its card draw).
- [ ] C4. Goryo's 43%, Amulet Titan 42%: slower than the real decks.
- [ ] C5. Affinity never casts Salvage Titan by sacrificing three artifacts.
- [ ] C6. Living End holds Disciple of Freyalise, Halo Forager, Superior Spider-Man.
- [ ] C7. Eldrazi Ramp misses lethal.
- [ ] C8. Blocking: the shared rule is crude on chump blocks and double blocks, but it beat the
      two hand-written blocking rules it was tested against: Boros Energy (f6d16a8: 34.7 -> 41.0
      vs Prowess) and Domain Zoo (cf66880: 30.0 -> 55.3 vs Energy).
- [ ] C9. Mulligans: each pilot has a hand-written keep rule; none is measured against outcomes.
- [~] C10. Any deck can now be played by `any_deck_pilot()`, badly where the deck lives on
      synergies: generic pilot vs own script against Energy, 200 games: Rakdos 52.0 vs 55.5,
      Prowess 52.5 vs 62.0, Dimir 26.0 vs 40.0, Blink 18.5 vs 35.5, Affinity 7.5 vs 46.5, Tron
      8.0 vs 45.0, Zoo 4.5 vs 35.5.

## D. We cannot tell how good it is (measurement)

- [ ] D1. Post-ban recorded results are too few to score the current lists (about 100 Modern
      matches in December). Accuracy is measured on 19 pre-ban pairings only (gap 11.7).
- [ ] D2. Game one only. No best-of-three accuracy number.
- [ ] D3. No Standard, Pioneer or Legacy accuracy number.
- [ ] D4. The fault finder's "never cast" lines cannot tell a fault from being short on mana.
- [ ] D5. The fault finder judges removal against one opponent (Boros Energy) only.
- [ ] D6. No check of a pilot's play against a human's play of the same position (replays).
- [ ] D7. The card-text gate on pull requests has not been read for why it fails.
- [x] D8. Tell which of a pilot's own rules help: `scripts/pilot_ablate.py` swaps one override
      at a time for the base rule over the same games (8697bc9). Run on 10 Modern field decks;
      not yet on the Standard, Pioneer and Legacy pilots.
- [ ] D9. Search as a measuring stick: where a searching pilot gains most over its script, the
      script's attacks or blocks are weakest (Zoo +8, Energy +6).

## E. The three uses

- [ ] E1. Practice opponent: a way for a person to make one side's decisions.
- [ ] E2. Replay review: load a position from a replay into a game the engine can continue.
      Sim side done: engine/position.py (a position as data), engine/advice.py (win rate
      from a position, win curve of a game), scripts/win_curve.py (JSON in, JSON out).
      Missing: the meta-analyzer turning a replay into positions (tapped state and token
      sizes are not in its replay data), and a pilot for the owner's deck.
- [ ] E3. Live advice: the same on a live position. Outside assistance at a tournament and
      possibly against a client's terms; check before use on a live account.
- [ ] E4. Say a play in words ("attack with A and B, hold C back, keep two mana up").
