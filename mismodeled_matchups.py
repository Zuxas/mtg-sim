"""
mismodeled_matchups.py -- registry of matchups the sim is KNOWN to model wrong.

Why this exists: the gauntlet (engine/match_runner.py::run_match) plays combo /
fast-interactive opponents out with hand-coded APLs that under-assemble their kill,
and the engine does not model OUR interaction (removal / graveyard hate) against
them. The pure-race ComboKillSampler alternative was prototyped + measured 2026-06-29
and REJECTED (it floors those cells the other way). So several gauntlet cells are
quantitatively wrong in a KNOWN direction. Consumers (deck-selection EV, sideboard
planning, the DECK ANALYSIS PROTOCOL context block) MUST down-weight these cells.

This is the cheap-and-honest mitigation: do NOT trust the listed cells as calibrated
win rates; trust the DIRECTION/severity noted here. See harness IMPERFECTIONS.md:
  - combo-decks-not-sampled-in-gauntlet-run_match
  - grixis-reanimator-match-apl-crashes-every-turn
  - locked-modern-boros-affinity-baseline-stale-63.5
and harness/knowledge/tech/boros-energy-postban-validation-2026-06-29.md.

NOTE: these are documentation of a known limitation, NOT calibration targets. Do
NOT reverse-fit any model to the 'truth' figures (they are real-world primer data,
the sim divergence is structural).
"""

# Keyed by normalized opponent name/archetype (lowercase, hyphens->spaces).
# direction: how the SIM errs relative to real-world truth.
MISMODELED_MATCHUPS = {
    "grixis reanimator": {
        "direction": "INVERTED",
        "sim": "~75% favored",
        "truth": "~38% (we are the DOG)",
        "why": "combo under-assembles via the played-out APL; sim cannot model our (limited) "
               "graveyard interaction. Sampler alternative lands ~24.5% (too pessimistic). Truth is between.",
    },
    "goryos vengeance": {
        "direction": "INFLATED",
        "sim": "~84-92%",
        "truth": "~73% (still favored)",
        "why": "combo under-fires; sign is correct but optimistic. Real edge comes from removal on the "
               "single fragile threat, which the gauntlet only partly captures.",
    },
    "living end": {
        "direction": "INFLATED",
        "sim": "~96%",
        "truth": "no primer cell (unknown)",
        "why": "cascade under-fires in the played-out APL; almost certainly not 96%.",
    },
    "gruul broodscale": {
        "direction": "INFLATED / STUB",
        "sim": "~89%",
        "truth": "~55%",
        "why": "the Broodscale APL is a SYNTHETIC creature-deck stub that does not model the infinite "
               "combo at all -- the cell only fills the field row.",
    },
    "izzet affinity": {
        "direction": "INFLATED",
        "sim": "~85-88%",
        "truth": "~44%",
        "why": "Affinity's artifact clock / Galvanic Blast reach / Thoughtcast card-advantage are "
               "undermodeled, so we beat it far more often in sim than in reality. (Same gap behind the "
               "stale 63.5% 'Modern lock'.)",
    },
    "izzet lesson": {
        "direction": "UNUSABLE",
        "sim": "~58% vs the field on match_runner, ~18% on match_engine",
        "truth": "PT Secrets of Strixhaven: 49.4% overall",
        "why": "the two engines disagree by 40 points and neither number is a simulated result. "
               "On match_runner the deck wins through a proxy that deals the opponent's whole life "
               "total when it has a card-advantage piece and a full hand; match_engine skips the "
               "proxy, and what is left cannot represent a deck that wins by card advantage over "
               "a long game. See issue #98.",
    },
    "jeskai lute": {
        "direction": "UNUSABLE",
        "sim": "not measured separately",
        "truth": "unknown",
        "why": "same win proxy as Izzet Lessons (Resonating Lute on board and a full hand deals "
               "the opponent's whole life total on match_runner). See issue #98.",
    },
    "uw control": {
        "direction": "INFLATED / UNVALIDATED",
        "sim": "~80-100%",
        "truth": "no primer cell (unknown)",
        "why": "the UW Control APL does not function as a control deck against aggro: measured over "
               "200 games vs Izzet Prowess it wins 3, the game lasts 5 turns, and it dies holding "
               "6.5 cards having cast about 2 spells (Solitude never; a sweeper once in 8 games). "
               "Every deck beats it, so the cell says nothing about the real matchup.",
    },
    "izzet spellementals": {
        "direction": "UNVALIDATED",
        "sim": "wins 13% of games vs Izzet Prowess; 36% vs Mono-Green Landfall",
        "truth": "PT Secrets of Strixhaven: 55% of matches vs Prowess, 39% vs Mono-Green Landfall",
        "why": "the pilot now casts its Elementals (#228) and the engine owns their discounts "
               "(#229), which brought the Landfall cell to its real number. The Prowess cell is "
               "still far off; Prowess is overrated against the whole field (#134).",
    },
    "landfall": {
        "direction": "UNDERPOWERED / UNVALIDATED",
        "sim": "Izzet Prowess wins 72% of games vs Mono-Green Landfall, 83% vs Selesnya Landfall",
        "truth": "PT Secrets of Strixhaven: Prowess wins 37% of matches against each",
        "why": "Mono-Green now sequences creatures before lands, plays every land the turn allows "
               "and uses both Escape Tunnel abilities (#227); Selesnya's invented landfall effects "
               "are gone (#223). Both are still well under their real results against Prowess. "
               "See issue #134.",
    },
    "amulet": {
        "direction": "UNVALIDATED",
        "sim": "n=60: 48% vs Boros Energy, 47% Eldrazi Tron, 67% Jeskai Blink, 90% Dimir Midrange, "
               "100% Ruby Storm",
        "truth": "not measured against real results",
        "why": "the match pilot runs the goldfish pilot (kill about turn 7) and never blocks or "
               "interacts; opposing pilots may not answer a Primeval Titan. The 90-100% cells are "
               "not believable. See issue #197.",
    },
}

# -- #139: decks with no match APL of their own --------------------------------
# These used to be registered under another archetype's match APL (Dimir
# Midrange ran Murktide's, Boros Dragons ran Azorius Momo's, ...). They are now
# left out of MATCH_APL_REGISTRY, so get_match_apl() plays their own goldfish
# APL through GoldfishAdapter: their own cards, but no opponent-aware decisions
# (removal targets, holding up interaction, blocks beyond the default).
# Matched on the exact name (spaces and hyphens removed), never by substring:
# "dimirmidrangejermey" has its own APL and must not inherit the flag.
_GOLDFISH_PILOT = (
    "dimirmidrange", "dimir", "dimiroculus", "borosdragons", "borordragons",
    "fourcolorelemental", "temuromniscience", "temuomniscience", "bantomniscience",
    "simicomniscience", "selesnyarhythm", "golgarikona", "golgaricontrol", "orzhovblink",
)
BORROWED_APL = {
    k: {
        "direction": "GOLDFISH PILOT",
        "sim": "own goldfish APL, opponent ignored",
        "truth": "unknown",
        "why": "no match APL of its own (it used to borrow another archetype's); the goldfish "
               "pilot casts its own cards but makes no opponent-aware decisions. See issue #139.",
    }
    for k in _GOLDFISH_PILOT
}



def _norm(name: str) -> str:
    return (name or "").lower().replace("-", " ").strip()


def lookup(name: str):
    """Return the mismodel record for an opponent name/key, or None."""
    key = _norm(name)
    if key.replace(" ", "") in BORROWED_APL:
        return BORROWED_APL[key.replace(" ", "")]
    for k, v in MISMODELED_MATCHUPS.items():
        kn = k.replace(" ", "")
        # kn in the spaceless key: "izzetlessons" and "izzetlesson" are the
        # same deck, and registry keys are written without spaces.
        if (kn == key.replace(" ", "") or k in key or key in k
                or kn in key.replace(" ", "")):
            return v
    return None


def mismodel_flag(name: str) -> str:
    """Inline annotation for a gauntlet matchup row, or '' if not mismodeled.
    e.g. '  [!MISMODEL INVERTED: sim ~75% favored vs truth ~38% (we are the DOG)]'"""
    rec = lookup(name)
    if not rec:
        return ""
    return f"  [!MISMODEL {rec['direction']}: sim {rec['sim']} vs truth {rec['truth']}]"


def legend() -> str:
    """A printable legend block listing all known-mismodeled cells. Append below
    any gauntlet table (esp. the full-field matrix where inline flags don't fit)."""
    lines = ["", "KNOWN MISMODELED MATCHUPS (do NOT trust these cells as calibrated WR -- trust the direction):"]
    for k, v in list(MISMODELED_MATCHUPS.items()) + list(BORROWED_APL.items()):
        lines.append(f"  - {k}: {v['direction']} (sim {v['sim']} vs truth {v['truth']}) -- {v['why']}")
    lines.append("  See harness IMPERFECTIONS.md (combo-decks-not-sampled-in-gauntlet-run_match) for the full analysis.")
    return "\n".join(lines)
