# Pilot calibration, 2026-12-31

Question: how far are the match pilots from real results, and which pilot is to blame?

## 1. Simulated game one against recorded results

Every Modern pairing with 150+ recorded matches in the meta-analyzer database (observed pairings,
2026), 1000 simulated games each with `engine.match_engine.run_match`, alternating play and draw.

Mean gap as the fixes in this branch went in:

| Step | Mean gap (points) |
|---|---|
| main | 31.8 |
| Izzet Prowess: Dragon's Rage Channeler has no prowess, Violent Urge does not draw | 29.7 |
| Dimir Midrange gets its own pilot; Prowess burn goes on the stack; its cantrips draw once | 27.3 |
| Goryo's pilot casts Faithful Mending, uses the Frog's discard, blocks and responds | 25.7 |
| Broodscale Combo: the real list and a pilot that runs the Blade of the Bloodchief loop | 22.5 |

Now:

| Gap | Pairing (win % of the first deck) | Sim | Recorded (matches) |
|---|---|---|---|
| 41.6 | Esper Blink vs Izzet Affinity | 83.5 | 41.9 (186) |
| 41.0 | Boros Energy vs Esper Blink | 89.9 | 48.9 (178) |
| 38.9 | Amulet Titan vs Izzet Prowess | 23.0 | 61.9 (155) |
| 35.9 | Izzet Affinity vs Izzet Prowess | 23.0 | 58.9 (341) |
| 34.5 | Izzet Prowess vs W-U-B-G Goryo's | 75.8 | 41.3 (167) |
| 31.2 | Goryo's Vengeance vs Izzet Prowess | 24.4 | 55.6 (196) |
| 29.7 | Boros Energy vs Izzet Affinity | 78.4 | 48.7 (230) |
| 23.8 | Dimir Midrange vs Izzet Prowess | 23.1 | 46.9 (160) |
| 23.3 | Eldrazi Tron vs Izzet Prowess | 39.9 | 63.2 (337) |
| 21.7 | Boros Energy vs Eldrazi Tron | 76.8 | 55.1 (198) |
| 21.0 | Broodscale Combo vs Izzet Prowess | 38.8 | 59.8 (174) |
| 20.9 | Esper Blink vs Izzet Prowess | 30.0 | 50.9 (336) |
| 17.8 | Esper Blink vs Mono Green Broodscale | 65.4 | 47.6 (227) |
| 15.4 | Izzet Prowess vs Mono Green Broodscale | 61.6 | 46.2 (353) |
| 10.1 | Domain Zoo vs Izzet Prowess | 45.5 | 55.6 (180) |
| 8.4 | Izzet Affinity vs Mono Green Broodscale | 30.5 | 38.9 (198) |
| 7.2 | Eldrazi Tron vs Izzet Affinity | 63.1 | 55.9 (220) |
| 2.7 | Boros Energy vs Izzet Prowess | 45.2 | 47.9 (282) |
| 2.2 | Eldrazi Tron vs Esper Blink | 50.0 | 47.8 (159) |

**Mean Gap 22.5 Over 19 Pairs.** A recorded match is best of three with sideboards and the sim number is game one,
so a few points of gap are expected; twenty are not.

Reading at the start: Izzet Prowess won 75-93% against everything, though its own kill turns were
plausible (turn 3 in 4% of games, turn 4 in 30%). The opponents neither raced nor interacted.

## 2. Pilot audit (`scripts/pilot_audit.py`)

150 games each against Boros Energy. `mull` = mulligans per game, `held` = share of drawn cards still
in hand at the end, `dead` = cards held at the end at least 80% of the times they were drawn.

| Deck key | Pilot class | Mull | Held | Win vs Energy | Never played |
|---|---|---|---|---|---|
| belcher | BelcherMatchAPL | 0.00 | 55% | 0% | 4x Chancellor of the Annex; 4x Irencrag Feat; 4x Chancellor of the Tangle; 4x Sea Gate Restoration; 4x Street Wraith; 4x Goblin Charbelcher |
| neobrand | NeobrandMatchAPL | 2.00 | 66% | 0% | 4x Griselbrand; 4x Street Wraith; 4x Autochthon Wurm; 4x Eldritch Evolution; 4x Force of Vigor; 4x Chancellor of the Tangle; 4x Simian Spirit Guide |
| rubystorm | RubyStormMatchAPL | 0.36 | 26% | 0% | - |
| uwcontrol | UWControlModernMatchAPL | 0.24 | 45% | 0% | 1x Day's Undoing; 1x Subtlety; 1x Teferi, Hero of Dominaria; 1x Force of Negation; 1x Jace, the Mind Sculptor; 1x Lórien Revealed |
| neoform | NeoformMatchAPL | 0.65 | 41% | 1% | 4x Allosaurus Rider; 4x Chancellor of the Tangle; 2x Ghalta, Stampede Tyrant; 1x Hooting Mandrills; 1x Atraxa, Grand Unifier; 1x Ureni, the Song Unending; 3x Generous Ent; 1x Griselbrand; 1x Xenagos, God of Revels |
| glockulous | GlockulousMatchAPL | 0.30 | 21% | 6% | 4x Archon of Cruelty |
| dimir | DimirMidrangeModernMatchAPL | 0.14 | 33% | 7% | 1x Sphinx's Revelation |
| orzhovblink | UWBlinkMatchAPL | 0.43 | 34% | 9% | 4x Overlord of the Balemurk; 4x Solitude; 4x Quantum Riddler |
| gruulbroodscale | GruulBroodscaleMatchAPL | 0.08 | 24% | 10% | 4x Glaring Fleshraker; 4x Kozilek's Command |
| affinity | IzzetAffinityMatchAPL | 0.33 | 22% | 15% | - |
| dimirmurktide | MurktideMatchAPL | 1.65 | 12% | 15% | - |
| espervengance | GoryosMatchAPL | 0.36 | 22% | 15% | - |
| yawgmoth | YawgmothMatchAPL | 1.39 | 14% | 17% | - |
| sultaimidrange | SultaiMidrangeMatchAPL | 0.44 | 32% | 18% | 2x Pick Your Poison |
| grixisreanimator | GrixisReanimatorMatchAPL | 0.36 | 39% | 23% | 4x Solitude; 4x Grief |
| eldrazitron | EldraziTronMatchAPL | 0.77 | 12% | 23% | - |
| jeskaiblink | JeskaiBlinkMatchAPL | 0.43 | 17% | 23% | - |
| amulettitan | AmuletTitanMatchAPL | 0.21 | 25% | 27% | - |
| livingend | LivingEndMatchAPL | 0.83 | 27% | 30% | 1x Commandeer; 1x Wistfulness; 4x Subtlety |
| broodscale | BroodscaleComboMatchAPL | 0.25 | 24% | 37% | - |
| grixismidrange | GrixisMidrangeMatchAPL | 0.16 | 12% | 49% | - |
| eldraziramp | EldraziRampMatchAPL | 0.29 | 9% | 49% | - |
| borosenergylowcurve | BorosEnergyMatchAPL | 0.21 | 14% | 51% | - |
| borosenergy | BorosEnergyMatchAPL | 0.15 | 14% | 54% | - |
| monored | MonoRedMatchAPL | 0.51 | 17% | 57% | - |
| 5chumans | HumansMatchAPL | 0.85 | 16% | 65% | - |

## 3. What the audit said at the start

- `dimirmidrange` was a proxy: the Izzet Murktide pilot on a Dimir control list. Its `keep()` wanted Ragavan,
  Dragon's Rage Channeler or Murktide Regent, none of which the deck has: 2.1 mulligans a game, 2% wins. Fixed.
- Goryo's won 1%: Faithful Mending was never cast, it never blocked, never responded. Improved (now see table).
- `broodscale` was an invented dork list whose pilot did not model the combo: 10% wins. Replaced.
- Still open: Belcher, Neoform, Neobrand never cast their payoff; Ruby Storm and UW Control win 0%;
  Orzhov Blink never casts Overlord of the Balemurk, Solitude or Quantum Riddler.

## 4. Known and not fixed

- Izzet Prowess: Cori-Steel Cutter, Mishra's Bauble, Lava Dart's flashback, Mutagenic Growth and Violent Urge
  are still moved by hand, so they cannot be countered; Bauble draws at once instead of next upkeep;
  Slickshot Show-Off's +2/+0 is applied as +2/+2; every Monk token keeps the equipment bonus.
- Subtlety's engine handler tucks a creature that is already on the battlefield (the card targets a spell).
- Kozilek's Command's engine handler is 2 damage to each creature, which is not one of its modes.
- `engine/match_runner.py` does not reset pilot state between games (`match_engine` does, #15).

## 5. Order of work

Esper Blink (Boros Energy beats it 90% in the sim, 49% recorded), Izzet Affinity, Amulet Titan, Eldrazi Tron,
then Goryo's and Dimir again. Each fix is measured with section 1 before and after.
