# Pilot calibration, 2026-12-31

Question: how far are the match pilots from real results, and which pilot is to blame?

## 1. Simulated game one against recorded results

Every Modern pairing with 150+ recorded matches in the meta-analyzer database (observed pairings,
2026), 1000 simulated games each with `engine.match_engine.run_match`, alternating play and draw.
Measured after the two Izzet Prowess rule fixes in this change (before them: mean gap 31.8).

| Gap | Pairing (win % of the first deck) | Sim | Recorded (matches) |
|---|---|---|---|
| 51.9 | Izzet Prowess vs W-U-B-G Goryo's | 93.2 | 41.3 (167) |
| 48.8 | Goryo's Vengeance vs Izzet Prowess | 6.8 | 55.6 (196) |
| 42.8 | Broodscale Combo vs Izzet Prowess | 17.0 | 59.8 (174) |
| 41.6 | Esper Blink vs Izzet Affinity | 83.5 | 41.9 (186) |
| 41.0 | Boros Energy vs Esper Blink | 89.9 | 48.9 (178) |
| 40.7 | Amulet Titan vs Izzet Prowess | 21.2 | 61.9 (155) |
| 38.0 | Izzet Affinity vs Izzet Prowess | 20.9 | 58.9 (341) |
| 38.0 | Dimir Midrange vs Izzet Prowess | 8.9 | 46.9 (160) |
| 36.7 | Izzet Prowess vs Mono Green Broodscale | 82.9 | 46.2 (353) |
| 32.4 | Esper Blink vs Mono Green Broodscale | 80.0 | 47.6 (227) |
| 29.7 | Boros Energy vs Izzet Affinity | 78.4 | 48.7 (230) |
| 28.5 | Eldrazi Tron vs Izzet Prowess | 34.7 | 63.2 (337) |
| 25.3 | Esper Blink vs Izzet Prowess | 25.6 | 50.9 (336) |
| 21.7 | Boros Energy vs Eldrazi Tron | 76.8 | 55.1 (198) |
| 18.5 | Izzet Affinity vs Mono Green Broodscale | 57.4 | 38.9 (198) |
| 13.2 | Domain Zoo vs Izzet Prowess | 42.4 | 55.6 (180) |
| 7.2 | Eldrazi Tron vs Izzet Affinity | 63.1 | 55.9 (220) |
| 6.9 | Boros Energy vs Izzet Prowess | 41.0 | 47.9 (282) |
| 2.2 | Eldrazi Tron vs Esper Blink | 50.0 | 47.8 (159) |

**Mean Gap 29.7 Over 19 Pairs.** A recorded match is best of three with sideboards and the sim number is game one,
so a few points of gap are expected; thirty are not.

Reading: Izzet Prowess wins 75-93% against everything, but its own kill turns are plausible
(turn 3 in 4% of games, turn 4 in 30%). The opponents are the problem: they neither race nor interact.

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
| espervengance | GoryosMatchAPL | 0.84 | 22% | 1% | - |
| dimir | MurktideMatchAPL | 2.10 | 20% | 2% | - |
| glockulous | GlockulousMatchAPL | 0.30 | 21% | 6% | 4x Archon of Cruelty |
| orzhovblink | UWBlinkMatchAPL | 0.43 | 34% | 9% | 4x Overlord of the Balemurk; 4x Solitude; 4x Quantum Riddler |
| broodscale | GruulBroodscaleMatchAPL | 0.08 | 24% | 10% | 4x Glaring Fleshraker; 4x Kozilek's Command |
| affinity | IzzetAffinityMatchAPL | 0.33 | 22% | 15% | - |
| dimirmurktide | MurktideMatchAPL | 1.65 | 12% | 15% | - |
| yawgmoth | YawgmothMatchAPL | 1.39 | 14% | 17% | - |
| sultaimidrange | SultaiMidrangeMatchAPL | 0.44 | 32% | 18% | 2x Pick Your Poison |
| grixisreanimator | GrixisReanimatorMatchAPL | 0.36 | 39% | 23% | 4x Solitude; 4x Grief |
| eldrazitron | EldraziTronMatchAPL | 0.77 | 12% | 23% | - |
| jeskaiblink | JeskaiBlinkMatchAPL | 0.43 | 17% | 23% | - |
| amulettitan | AmuletTitanMatchAPL | 0.21 | 25% | 27% | - |
| livingend | LivingEndMatchAPL | 0.83 | 27% | 30% | 1x Commandeer; 1x Wistfulness; 4x Subtlety |
| grixismidrange | GrixisMidrangeMatchAPL | 0.16 | 12% | 49% | - |
| eldraziramp | EldraziRampMatchAPL | 0.29 | 9% | 49% | - |
| borosenergylowcurve | BorosEnergyMatchAPL | 0.21 | 14% | 51% | - |
| borosenergy | BorosEnergyMatchAPL | 0.15 | 14% | 54% | - |
| monored | MonoRedMatchAPL | 0.51 | 17% | 57% | - |
| 5chumans | HumansMatchAPL | 0.85 | 16% | 65% | - |

## 3. What this says

- `dimirmidrange` is a proxy: the Izzet Murktide pilot on a Dimir control list. Its `keep()` wants Ragavan,
  Dragon's Rage Channeler or Murktide Regent, none of which the deck has, so it mulligans to four (2.1 a game).
- Belcher, Neoform, Neobrand never cast their payoff. Ruby Storm, UW Control, Goryo's win 0-1%.
- Broodscale never casts Glaring Fleshraker or Kozilek's Command.
- These are the pilots that make every pairing against them read 75%+ for the other side.

## 4. Order of work

By recorded matches: Izzet Affinity, Esper Blink, Eldrazi Tron, Mono Green Broodscale, Goryo's Vengeance,
Domain Zoo, Dimir Midrange, Amulet Titan. Each fix is measured with section 1 before and after.
