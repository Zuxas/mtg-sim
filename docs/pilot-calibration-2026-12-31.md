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
| Broodscale Combo: the real list (pre-ban) and a pilot that runs the Blade of the Bloodchief loop | 22.5 |
| Esper Blink: evoked Solitude is sacrificed, default blocks, impending and warp, one Overlord trigger | 21.9 |
| Izzet Affinity: Mox Opal mana, Kappa grows, Munitions need an outlet, Urza's Saga works | 18.6 |
| Eldrazi Tron: Expedition Map finds Tron, default blocks, post-ban cards | 17.2 |
| Dimir Midrange: post-ban Frog list, threats cast on its own turn | 16.9 |
| Engine: Force of Negation and Subtlety can be cast by exiling a blue card | 16.3 |
| Amulet Titan: blocks (it refused every block before) | 15.3 |
| Second main phase no longer throws cards away (counterspells for every match pilot; Goryo's, Dimir, Blink cast nothing there); Goryo's casts its removal and warps Riddler | 14.6 |
| Esper Blink: stops attacking into boards that eat the attacker, keeps blockers under pressure, removes one-power engine creatures | 13.8 |
| Esper Blink: evoked Solitude kept with Ephemerate (was pitching the Ephemerate), no second Phelia, full-cost creatures before warp; engine: a shock land enters tapped at 4 life or less | 13.4 |
| Ward: Blink, Boros Energy and Prowess removal no longer targets a warded creature (Kappa Cannoneer, ward {4}) | 12.5 |
| Ward for the other pilots that resolve their own removal (Tron, Dimir, Goryo's, the MatchAPL and AwareMatchAPL defaults); the rule is right and the average went up 0.3 (Tron now loses more to Affinity than recorded) | 12.8 |
| Izzet Affinity: blocks with creatures that arrived this turn, Drone tokens block only flyers, stops attacking with everything | 12.2 |
| Removal aims at a creature card before a token (Dimir killed the Cat token and left Ajani and Guide of Souls); same rule in Blink and Goryo's | 11.9 |
| Engine: a fetch land finds a colour the deck is missing before a basic. The average went UP: Izzet Prowess used to fetch Mountains and sit on blue cards, which hid how slow the decks racing it are (Amulet Titan, Eldrazi Tron, Broodscale, Goryo's) | 14.3 |
| Engine: Chalice of the Void counters spells (it was a log line and arrived on two for free); Tron casts it for X = 1; Goryo's Frog grows before blocks | 13.7 |
| Eldrazi Tron: big spells cost their full mana (the cost came out of the Tron bonus only), no second Ugin or Karn, Devourer before Ugin | 13.4 |
| Engine: Psychic Frog draws when it connects (it was a plain 1/2 outside the Zoo pilot); Dimir taps its whole budget when a proactive card fits | 13.1 |
| Engine: Orcish Bowmasters amasses when it enters; Dimir's Psychic Frog discards spare lands to grow. Dimir vs Prowess now overshoots (53 vs 47) | 13.3 |
| Amulet Titan: with one land drop, plays a land that stays instead of bouncing its only land every turn (kill turn 7.0 -> 6.8; post-ban list 8.9 -> 7.8). Living End itself can be countered | 13.1 (b) |
| Amulet Titan: Lotus Field pays blue for the Tolaria West transmute; Hanweir Battlements taps for mana unless a Titan can arrive; Crumbling Vestige makes green (kill turn 6.8 -> 6.6). Amulet vs Prowess 36 -> 38 (recorded 62) | 13.0 |
| Engine: the cleanup discard is the player's choice (Goryo's bins its target, holds a land to reach eight cards, feeds spare cards to the Frog: kill turn 9.2 -> 8.4); a shock land costs life, and a fetch finds an untapped land, only when one more mana lets the hand cast more this turn | 12.4 |
| Engine: Trinisphere sets a cost floor of three on every spell paid from a mana pool (it was a log line). Eldrazi Tron casts it against decks of one- and two-drops, and Karn's wish finds it (was: draw a card) | 12.2 |
| Affinity respects Karn, the Great Creator (no Mox Opal mana, no Arcbound Ravager sacrifice while Karn is out). Tron vs Affinity 44 -> 46 (recorded 56) | 12.1 |
| Fault finder (scripts/pilot_faults.py) and its first fixes: a land drawn during the turn is still played (engine); Goryo's casts Otherworldly Gaze and Nihil Spellbomb; Zoo warps Quantum Riddler | 12.0 |
| A card with a land on its back is played as that land when short on lands (engine); Esper Blink casts Fatal Push on the opponent's turn; Dimir aims removal at the next creature when the best is out of reach; Amulet's later Spelunkings | 11.8 |
| Esper Blink keeps hands with land-faced cards and casts Solitude for its full cost | 11.7 |

Now:

| Gap | Pairing (win % of the first deck) | Sim | Recorded (matches) |
|---|---|---|---|
| 27.4 | Boros Energy vs Esper Blink | 76.3 | 48.9 (178) |
| 23.3 | Broodscale Combo vs Izzet Prowess | 36.5 | 59.8 (174) |
| 20.1 | Amulet Titan vs Izzet Prowess | 41.8 | 61.9 (155) |
| 19.9 | Esper Blink vs Mono Green Broodscale | 67.5 | 47.6 (227) |
| 17.6 | Izzet Prowess vs Mono Green Broodscale | 63.8 | 46.2 (353) |
| 17.1 | Izzet Prowess vs W-U-B-G Goryo's | 58.4 | 41.3 (167) |
| 15.8 | Goryo's Vengeance vs Izzet Prowess | 39.8 | 55.6 (196) |
| 14.2 | Eldrazi Tron vs Izzet Prowess | 49.0 | 63.2 (337) |
| 13.6 | Eldrazi Tron vs Izzet Affinity | 42.3 | 55.9 (220) |
| 13.5 | Esper Blink vs Izzet Affinity | 55.4 | 41.9 (186) |
| 8.7 | Izzet Affinity vs Izzet Prowess | 50.2 | 58.9 (341) |
| 8.3 | Dimir Midrange vs Izzet Prowess | 55.2 | 46.9 (160) |
| 7.6 | Eldrazi Tron vs Esper Blink | 55.4 | 47.8 (159) |
| 3.4 | Boros Energy vs Izzet Affinity | 52.1 | 48.7 (230) |
| 3.4 | Domain Zoo vs Izzet Prowess | 52.2 | 55.6 (180) |
| 3.1 | Boros Energy vs Izzet Prowess | 44.8 | 47.9 (282) |
| 2.8 | Izzet Affinity vs Mono Green Broodscale | 41.7 | 38.9 (198) |
| 1.8 | Esper Blink vs Izzet Prowess | 49.1 | 50.9 (336) |
| 0.4 | Boros Energy vs Eldrazi Tron | 54.7 | 55.1 (198) |

**Mean Gap 11.7 Over 19 Pairs.** A recorded match is best of three with sideboards and the sim number is game one,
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
| dimirmidrangepostban | DimirMidrangeModernMatchAPL | 0.35 | 35% | 3% | 3x Force of Negation; 2x Sink into Stupor; 1x Murktide Regent |
| glockulous | GlockulousMatchAPL | 0.30 | 21% | 6% | 4x Archon of Cruelty |
| dimir | DimirMidrangeModernMatchAPL | 0.14 | 29% | 8% | - |
| orzhovblink | UWBlinkMatchAPL | 0.43 | 34% | 9% | 4x Overlord of the Balemurk; 4x Solitude; 4x Quantum Riddler |
| gruulbroodscale | GruulBroodscaleMatchAPL | 0.08 | 24% | 10% | 4x Glaring Fleshraker; 4x Kozilek's Command |
| dimirmurktide | MurktideMatchAPL | 1.65 | 12% | 15% | - |
| espervengance | GoryosMatchAPL | 0.36 | 22% | 15% | - |
| esperblinkpostban | EsperBlinkMatchAPL | 0.48 | 17% | 17% | - |
| yawgmoth | YawgmothMatchAPL | 1.39 | 14% | 17% | - |
| sultaimidrange | SultaiMidrangeMatchAPL | 0.44 | 32% | 18% | 2x Pick Your Poison |
| grixisreanimator | GrixisReanimatorMatchAPL | 0.36 | 39% | 23% | 4x Solitude; 4x Grief |
| jeskaiblink | JeskaiBlinkMatchAPL | 0.43 | 17% | 23% | - |
| amulettitan | AmuletTitanMatchAPL | 0.21 | 25% | 27% | - |
| livingend | LivingEndMatchAPL | 0.83 | 27% | 30% | 1x Commandeer; 1x Wistfulness; 4x Subtlety |
| eldrazitronpostban | EldraziTronMatchAPL | 0.24 | 6% | 33% | - |
| broodscale | BroodscaleComboMatchAPL | 0.25 | 24% | 37% | - |
| affinity | IzzetAffinityMatchAPL | 0.17 | 18% | 42% | - |
| izzetaffinitypostban | IzzetAffinityMatchAPL | 0.16 | 13% | 44% | 1x Salvage Titan |
| borosenergypostban | BorosEnergyMatchAPL | 0.23 | 13% | 47% | - |
| eldrazitron | EldraziTronMatchAPL | 0.25 | 7% | 49% | - |
| grixismidrange | GrixisMidrangeMatchAPL | 0.16 | 12% | 49% | - |
| eldraziramp | EldraziRampMatchAPL | 0.29 | 9% | 49% | - |
| borosenergylowcurve | BorosEnergyMatchAPL | 0.21 | 14% | 51% | - |
| borosenergy | BorosEnergyMatchAPL | 0.15 | 14% | 54% | - |
| monored | MonoRedMatchAPL | 0.51 | 17% | 57% | - |
| izzetprowesspostban | IzzetProwessMatchAPL | 0.71 | 9% | 63% | - |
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

Goryo's (the two worst pairings), Amulet Titan, Esper Blink against Boros Energy, Eldrazi Tron, Dimir again.
Each fix is measured with section 1 before and after.

## 6. The lists are pre-ban

`gen/ban_list.py`: Basking Broodscale and Malevolent Rumble were banned in Modern on 2026-11-30. The Modern
deck files here are from April 2026 and `tests/deck_legality_baseline.json` lists many that hold banned cards
(Boros Energy: Phlage). The recorded results used above are from all of 2026, so this calibration is of the
pilots against the old format.

Post-ban lists (newest top finish in the meta database, December 2026) are separate decks, so the old ones
stay for calibration: `borosenergypostban`, `eldrazitronpostban`, `dimirmidrangepostban`,
`izzetaffinitypostban`, `esperblinkpostban`, `izzetprowesspostban`. Each pilot names every nonland card of
its post-ban list except Affinity (Salvage Titan, Preordain, Sink into Stupor), Blink (Pest Control, Boggart
Trawler), Prowess (Pompous Battlemage) and Dimir (Sink into Stupor).

Only 16 post-ban Boros Energy matches are recorded, so the post-ban numbers cannot be calibrated yet.
December field without a usable post-ban pilot: Rakdos Delirium 4.4% and Azorius Chant 3.8% (no pilot),
Amulet Titan 4.3% (5% against Energy with the new list), Living End 4.2%, Ruby Storm 4.0%, Goryo's 3.2%,
Domain Zoo 2.4%; Dimir Midrange 6.0% has a pilot that wins 9% against Energy, which is not believable.
