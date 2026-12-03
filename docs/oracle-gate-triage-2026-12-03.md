# Oracle gate baseline: triage of the 65 known FAILs

2026-12-03. `tests/oracle_baseline.json` lists 65 (pilot, card) pairs the Oracle AI gate
already failed when the baseline was taken (#147). The gate did not keep its reasons, so
this is a fresh read of each pilot against the card text in
`data/rules_reference/scryfall_oracle_cards.json`.

## How each card is used

| Class | Count | Meaning |
|---|---|---|
| hand-resolved | 30 | the pilot removes the card from hand and applies the effect itself |
| referenced | 18 | the name appears only in sets, keep rules or target lists |
| engine-cast | 9 | cast with `gs.cast_spell`; the engine handler does the effect |
| listed-only | 8 | a constant that is never used |

The 26 referenced and listed-only entries have no effect in the pilot to compare with
the card, so the gate was judging a comment or nothing: accepted, no action. The
engine-cast entries are right or wrong in the engine handler, not here.

## Real gaps (grouped into four issues)

- **A (#195). Cast for free when the mana is not there.** `pay(cost) if can_pay(cost) else None`,
  20 places in these 8 pilots. The spell resolves either way.
- **B (#196). Wrong target or wrong effect.** World Breaker, Devourer of Destiny, Ugin, Expedition
  Map, Galvanic Discharge, Orim's Chant, Fatal Push, Thoughtseize.
- **C (#197). Amulet Titan mana.** A bounce land gives 1 mana with no Amulet and 3 every turn with
  one (the card: 2, and 4 on the turn it enters with Amulet); Spelunking counts as haste; Primeval Titan
  and Scapeshift are not paid for.
- **D (#198). Hand-resolved removal skips the rules.** Creatures are taken off the opponent's
  battlefield directly: no hexproof, ward, protection or indestructible, no revolt flag,
  no dies triggers, tokens go to the graveyard.

Fixing any of these changes `apl/*_match.py`, so each fix runs the Oracle gate.

## All 65

`REAL` = a gap in one of the issues. `simplified` = accepted, stays in the baseline.
Hand-resolved entries with no note were not read line by line (mostly Jeskai Blink).

| Pilot | Card | Use | Verdict |
|---|---|---|---|
| amulet_titan | Aftermath Analyst | listed-only | accepted: constant never used |
| amulet_titan | Arboreal Grazer | engine-cast | ok: engine handler |
| amulet_titan | Malevolent Rumble | hand-resolved | simplified: draws the top card instead of choosing from four; the Spawn is logged, not made |
| amulet_titan | Scapeshift | hand-resolved | REAL: not paid for, sacrifices and fetches nothing, adds mana even with no Amulet (#197) |
| amulet_titan | Spelunking | engine-cast | REAL: treated as a haste source; the card gives no haste (#197) |
| amulet_titan | Urza's Saga | listed-only | accepted: constant never used |
| domain_zoo | Doorkeeper Thrull | engine-cast | simplified: comment says "this turn"; the static ability is not modelled |
| domain_zoo | Leyline Binding | hand-resolved | simplified: paid from any-colour mana only; target taken off directly (#198) |
| domain_zoo | Lightning Bolt | hand-resolved | simplified: creature taken off directly (#198) |
| domain_zoo | Prismatic Ending | referenced | accepted: name only, no effect in the pilot |
| domain_zoo | Thraben Charm | referenced | accepted: name only, no effect in the pilot |
| domain_zoo | Tribal Flames | hand-resolved | REAL: cast free when {1}{R} cannot be paid (#195) |
| eldrazi_ramp | Ancient Stirrings | listed-only | accepted: constant never used |
| eldrazi_ramp | Devourer of Destiny | hand-resolved | REAL: exiles any nonland permanent; the card says one that is one or more colours (#196) |
| eldrazi_ramp | Icetill Explorer | listed-only | accepted: constant never used |
| eldrazi_ramp | Kozilek's Command | listed-only | accepted: constant never used |
| eldrazi_ramp | Kozilek's Return | hand-resolved | REAL: cast free when {2}{R} cannot be paid (#195); damage as a toughness check (#198) |
| eldrazi_ramp | Sire of Seven Deaths | hand-resolved | simplified: ward not modelled |
| eldrazi_ramp | Sowing Mycospawn | hand-resolved | REAL: free-cast pattern (#195); adds one mana now, puts no land onto the battlefield |
| eldrazi_ramp | Talisman of Impulse | hand-resolved | simplified: no 1 damage for coloured mana |
| eldrazi_ramp | World Breaker | hand-resolved | REAL: exiles creatures; the card says artifact, enchantment or land (#196) |
| eldrazi_tron | Devourer of Destiny | hand-resolved | REAL: same as Eldrazi Ramp (#196) |
| eldrazi_tron | Dismember | hand-resolved | simplified: always pays 4 life; free-cast pattern (#195) |
| eldrazi_tron | Expedition Map | hand-resolved | REAL: pays {1} from hand and draws a card; the card costs {1} to cast, {2} to use, and finds a land (#196) |
| eldrazi_tron | Kozilek's Command | hand-resolved | simplified: one mode only |
| eldrazi_tron | Relic of Progenitus | listed-only | accepted: constant never used |
| eldrazi_tron | Sowing Mycospawn | engine-cast | accepted here: effect is in the engine handler |
| eldrazi_tron | Talisman of Impulse | listed-only | accepted: constant never used |
| eldrazi_tron | Talisman of Resilience | listed-only | accepted: constant never used |
| eldrazi_tron | Thought-Knot Seer | engine-cast | accepted here: effect is in the engine handler |
| eldrazi_tron | Ugin, Eye of the Storms | hand-resolved | REAL: exiles any nonland permanent; the card says coloured (#196) |
| eldrazi_tron | Ulamog, the Ceaseless Hunger | hand-resolved | ok apart from #198 |
| goryos | Fatal Push | hand-resolved | REAL: ignores revolt, which the engine now tracks (#196) |
| goryos | Prismatic Ending | referenced | accepted: name only, no effect in the pilot |
| goryos | Psychic Frog | engine-cast | accepted here: effect is in the engine handler |
| goryos | Solitude | hand-resolved | ok apart from #198 |
| goryos | Thoughtseize | hand-resolved | REAL (small): can take a land; free-cast pattern (#195) |
| goryos | Ulamog, the Defiler | referenced | accepted: name only, no effect in the pilot |
| humans | Adeline, Resplendent Cathar | referenced | accepted: name only, no effect in the pilot |
| humans | Aether Vial | hand-resolved | simplified: pilot keeps its own Vial counters; free-cast pattern (#195) |
| humans | Coppercoat Vanguard | referenced | accepted: name only, no effect in the pilot |
| humans | Esper Sentinel | referenced | accepted: name only, no effect in the pilot |
| humans | Guide of Souls | referenced | accepted: name only, no effect in the pilot |
| humans | Mantis Rider | referenced | accepted: name only, no effect in the pilot |
| humans | Meddling Mage | referenced | accepted: name only, no effect in the pilot |
| humans | Noble Hierarch | referenced | accepted: name only, no effect in the pilot |
| humans | Phantasmal Image | referenced | accepted: name only, no effect in the pilot |
| humans | Thalia, Guardian of Thraben | referenced | accepted: name only, no effect in the pilot |
| jeskai_blink | Ephemerate | hand-resolved | not read line by line |
| jeskai_blink | Fable of the Mirror-Breaker | hand-resolved | not read line by line |
| jeskai_blink | Galvanic Discharge | hand-resolved | REAL: damage is 2 + stored energy and energy is never spent; the card gives 3 energy and deals what you pay (#196) |
| jeskai_blink | Lightning Bolt | hand-resolved | free-cast pattern (#195); #198 |
| jeskai_blink | March of Otherworldly Light | referenced | accepted: name only, no effect in the pilot |
| jeskai_blink | Phelia, Exuberant Shepherd | referenced | accepted: name only, no effect in the pilot |
| jeskai_blink | Phlage, Titan of Fire's Fury | hand-resolved | not read line by line |
| jeskai_blink | Solitude | hand-resolved | not read line by line |
| jeskai_blink | Strix Serenade | hand-resolved | free-cast pattern (#195); the Bird token is made without the flying tag |
| jeskai_blink | Teferi, Time Raveler | engine-cast | accepted here: effect is in the engine handler |
| jeskai_blink | Wrath of the Skies | referenced | accepted: name only, no effect in the pilot |
| jeskai_control | Flame of Anor | referenced | accepted: name only, no effect in the pilot |
| jeskai_control | Narset, Parter of Veils | engine-cast | accepted here: effect is in the engine handler |
| jeskai_control | Orim's Chant | hand-resolved | REAL: used as "prevent one attacker's damage"; the card stops spells, and attacks only when kicked (#196) |
| jeskai_control | Prismatic Ending | referenced | accepted: name only, no effect in the pilot |
| jeskai_control | Solitude | hand-resolved | ok apart from #198 |
| jeskai_control | Supreme Verdict | engine-cast | accepted here: effect is in the engine handler |
