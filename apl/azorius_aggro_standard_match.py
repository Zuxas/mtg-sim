"""apl/azorius_aggro_standard_match.py -- Azorius Merfolk match APL."""
from apl.match_apl import MatchAPL
from apl.azorius_aggro_standard import AzoriusAggroAPL


class AzoriusAggroStandardMatchAPL(MatchAPL, AzoriusAggroAPL):
    ARCHETYPE = "aggro"
    # Merfolk tribal with Deepchannel Duelist Lord pump — the plan is
    # to swing every turn regardless of trade math. Lord-buffed 3/3s
    # trading with opp 3/3s still chips through over time.
    ATTACK_ALL_IN = True
    # #128: Get Lost and Kutzil's Flanker are sideboard cards, not main; the
    # deck already runs 4 Tishana's Tidebinder main, so none come in.
    SB_PLANS = {
        "control": (
            ["2 Negate", "2 Spell Pierce", "2 Kutzil's Flanker"],
            ["4 Floodpits Drowner", "2 Wanderbrine Trapper"],
        ),
        "aggro": (
            ["2 Get Lost", "2 Temporary Lockdown"],
            ["4 Silvergill Mentor"],
        ),
        "combo": (
            ["3 Soul-Guide Lantern", "2 Negate", "2 Spell Pierce"],
            ["4 Silvergill Mentor", "2 Wanderbrine Trapper", "1 Three Steps Ahead"],
        ),
        "ramp": (
            ["2 Negate", "2 Spell Pierce", "2 Temporary Lockdown"],
            ["4 Silvergill Mentor", "2 Wanderbrine Trapper"],
        ),
        "tempo": (
            ["2 Get Lost", "2 Spell Pierce"],
            ["4 Silvergill Mentor"],
        ),
    }
