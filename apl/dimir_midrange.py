"""apl/dimir_midrange.py — Dimir Midrange APL (Modern)
Piloting decks/dimir_midrange_modern.txt (registry keys dimirmidrange, dimir).

Game plan: flash threats (Orcish Bowmasters, Subtlety, Wan Shi Tong) backed by
cheap removal (Fatal Push, Sheoldred's Edict) and card flow (Consult the Star
Charts). Counterspell / Spell Snare / Force of Negation are held: this is a
goldfish pilot (the match path wraps it in GoldfishAdapter, flagged GOLDFISH
PILOT in mismodeled_matchups.py), so there is nothing to counter.
Kill clock: slow, T7+ flyer beatdown.
"""
from apl.base_apl import BaseAPL
from apl.sb_mixin import SBPlanMixin
from engine.game_state import GameState

BOWMASTERS  = "Orcish Bowmasters"
SUBTLETY    = "Subtlety"
WAN_SHI     = "Wan Shi Tong, Librarian"
KAITO       = "Kaito, Bane of Nightmares"
SNAPCASTER  = "Snapcaster Mage"
PUSH        = "Fatal Push"
EDICT       = "Sheoldred's Edict"
CONSULT     = "Consult the Star Charts"
COUNTERSPELL = "Counterspell"
SPELL_SNARE = "Spell Snare"
FORCE_NEG   = "Force of Negation"
CLING       = "Cling to Dust"
REVELATION  = "Sphinx's Revelation"

THREATS = (BOWMASTERS, SUBTLETY, WAN_SHI, KAITO)
INTERACTION = {PUSH, EDICT, COUNTERSPELL, SPELL_SNARE, FORCE_NEG}
# Never cast proactively (reactive in a real game; nothing to hit in goldfish).
HELD = {COUNTERSPELL, SPELL_SNARE, FORCE_NEG}
# Bottom order after a mulligan: first entry goes to the bottom first.
BOTTOM_ORDER = (CLING, REVELATION, SNAPCASTER, SPELL_SNARE, FORCE_NEG, EDICT,
                COUNTERSPELL, CONSULT, PUSH, KAITO, WAN_SHI, SUBTLETY, BOWMASTERS)


class DimirMidrangeAPL(SBPlanMixin, BaseAPL):
    name = "Dimir Midrange"
    win_condition_damage = 20
    max_turns = 14

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 5 or mulligans >= 2:
            return any(c.is_land() for c in hand)
        lands = sum(1 for c in hand if c.is_land())
        action = sum(1 for c in hand if c.name in INTERACTION or c.name in THREATS)
        return 2 <= lands <= 4 and action >= 1

    def bottom(self, hand, n):
        """Exactly n cards: lands past the third, then spells by BOTTOM_ORDER,
        then the remaining lands."""
        lands = [c for c in hand if c.is_land()]
        rank = {name: i for i, name in enumerate(BOTTOM_ORDER)}
        spells = sorted((c for c in hand if not c.is_land()),
                        key=lambda c: rank.get(c.name, -1))
        return (lands[3:] + spells + lands[:3])[:n]

    def _cast_named(self, gs: GameState, names) -> bool:
        cast = False
        for name in names:
            for card in list(gs.hand()):
                if card.name == name and gs.mana_pool.can_cast(card.mana_cost, card.cmc):
                    if gs.cast_spell(card):
                        cast = True
                    break
        return cast

    def _cheapest_castable(self, gs: GameState, tag_filter=None):
        """BaseAPL's postcombat cast-all goes through here: never the HELD
        counters (main_phase2 in goldfish, GoldfishAdapter.main_phase2 in match)."""
        candidates = [
            c for c in gs.hand()
            if not c.is_land() and c.name not in HELD
            and gs.mana_pool.can_cast(c.mana_cost, c.cmc)
            and (tag_filter is None or c.has(tag_filter))
        ]
        return min(candidates, key=lambda c: c.cmc) if candidates else None

    def main_phase(self, gs: GameState):
        self._play_land_if_able(gs)
        self._cast_named(gs, THREATS)
        self._cast_named(gs, (CONSULT, PUSH, EDICT))
