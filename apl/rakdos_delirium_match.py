"""
apl/rakdos_delirium_match.py -- Rakdos Delirium (Modern, post-ban; 4.4% of the December field).

A one-mana-creature deck that grows off its own graveyard: Nethergoyf (power = card types
in the graveyard), Dark Matter Manipulator (mills three, +2/+0 per seven cards there),
Moonshadow (a 7/7 that sheds a -1/-1 counter whenever a permanent card reaches the
graveyard), Fear of Missing Out and Detective's Phoenix, backed by Lightning Bolt, Unholy
Heat, Thoughtseize and free cyclers (Street Wraith, Mishra's Bauble, Troll of Khazad-dum).

There was no pilot for this deck. Every card it plays is resolved here (the engine
handlers are switched off for them), each through gs.cast_spell so it can be countered.

Known gaps (ponytail): Fear of Missing Out's extra combat is one more hit from the best
attacker when the opponent has no creature; Detective's Phoenix is only hard-cast (no
bestow from the graveyard); Nethergoyf's escape, Blood Moon and Nihil Spellbomb are not
used; Mishra's Bauble draws at once; Whispers of Emrakul discards the opponent's
most expensive cards, not random ones.
"""
from data.card import Tag
from apl.match_apl import MatchAPL
from engine.match_state import safe_power, safe_toughness, has_ward

GOYF = "Nethergoyf"
MANIPULATOR = "Dark Matter Manipulator"
MOONSHADOW = "Moonshadow"
FOMO = "Fear of Missing Out"
PHOENIX = "Detective's Phoenix"
WRAITH = "Street Wraith"
TROLL = "Troll of Khazad-d\u00fbm"
BAUBLE = "Mishra's Bauble"
BOLT = "Lightning Bolt"
HEAT = "Unholy Heat"
PUSH = "Fatal Push"
THOUGHTSEIZE = "Thoughtseize"
WHISPERS = "Whispers of Emrakul"
SPELLBOMB = "Nihil Spellbomb"

CREATURES = (MOONSHADOW, GOYF, MANIPULATOR, FOMO, PHOENIX)       # cast order
RESOLVED_HERE = frozenset({GOYF, MANIPULATOR, MOONSHADOW, FOMO, PHOENIX, WRAITH, TROLL, BAUBLE,
                           BOLT, HEAT, PUSH, THOUGHTSEIZE, WHISPERS, SPELLBOMB})
TYPES = ("land", "creature", "instant", "sorcery", "artifact", "enchantment", "planeswalker",
         "kindred", "battle")


def _is_creature(c):
    return c.has(Tag.CREATURE) and not c.is_land()


def _is_permanent(c):
    t = (c.type_line or "").lower()
    return "instant" not in t and "sorcery" not in t


class RakdosDeliriumMatchAPL(MatchAPL):
    name = "Rakdos Delirium"
    win_condition_damage = 20
    max_turns = 12

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4:
            return True
        lands = sum(1 for c in hand if c.is_land())
        free = sum(1 for c in hand if c.name in (BAUBLE, WRAITH))
        threats = sum(1 for c in hand if c.name in CREATURES)
        if lands == 0 or lands > 4:
            return False
        if lands == 1:
            return free >= 2 and threats >= 1
        return threats >= 1 or mulligans >= 1

    def bottom(self, hand, n):
        lands = [c for c in hand if c.is_land()]
        spells = sorted([c for c in hand if not c.is_land()], key=lambda c: c.name in CREATURES)
        return (lands[3:] + spells)[:n]

    # ------------------------------------------------------------------ graveyard maths
    def _types(self, gs):
        found = set()
        for c in gs.zones.graveyard:
            t = (c.type_line or "").lower()
            found |= {k for k in TYPES if k in t}
        return len(found)

    def _delirium(self, gs):
        return self._types(gs) >= 4

    def _refresh(self, gs):
        """Sizes that follow the graveyard. Called before every decision that reads them."""
        types = self._types(gs)
        yard = len(gs.zones.graveyard)
        permanents = sum(1 for c in gs.zones.graveyard if _is_permanent(c))
        for c in gs.zones.battlefield:
            if c.name == GOYF:
                c.power, c.toughness = str(types), str(types + 1)
            elif c.name == MANIPULATOR:
                c.power = str(1 + 2 * (yard // 7))
            elif c.name == MOONSHADOW:
                seen = getattr(c, "_yard_seen", None)
                if seen is None:                     # just arrived: six -1/-1 counters
                    c.counters = -6
                elif permanents > seen:
                    c.counters = min(0, (c.counters or 0) + permanents - seen)
                c._yard_seen = permanents

    # ------------------------------------------------------------------ casting
    def _cast(self, gs, card):
        """Cast through the stack. True if it resolved (it may have been countered)."""
        if not gs.mana_pool.can_cast(card.mana_cost, card.cmc):
            return False
        if not gs.cast_spell(card):
            return False
        return not getattr(gs, "last_cast_countered", False)

    def _burn_face(self, gs, opponent, n):
        if opponent is not None:
            opponent.life -= n
        else:
            gs.damage_dealt += n

    def _target(self, opponent, max_toughness=None, max_mv=None):
        if opponent is None:
            return None
        pool = [c for c in opponent.zones.battlefield if _is_creature(c) and not has_ward(c)
                and (max_toughness is None or safe_toughness(c) <= max_toughness)
                and (max_mv is None or getattr(c, "cmc", 0) <= max_mv)
                and (safe_power(c) >= 2 or getattr(c, "cmc", 0) >= 1)]
        if not pool:
            return None
        return max(pool, key=lambda c: (getattr(c, "cmc", 0) >= 1, safe_power(c), getattr(c, "cmc", 0)))

    def _kill(self, gs, opponent, victim, why):
        opponent.zones.battlefield.remove(victim)
        if getattr(victim, "cmc", 0) or victim.mana_cost:
            opponent.zones.graveyard.append(victim)
        gs._log(f"  {why}: kill {victim.name}")

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase2(self, gs):
        """Nothing: the main phase casts what this deck wants."""

    def main_phase_match(self, gs, opponent):
        gs.resolved_by_pilot = RESOLVED_HERE
        self._free_cards(gs)
        lands = [c for c in gs.zones.hand if c.is_land()]
        if lands and not gs.land_played:
            gs.play_land(lands[0])
        gs.tap_lands()
        self._refresh(gs)

        # Troll of Khazad-dum: swampcycling {1} when short on lands.
        for c in list(gs.zones.hand):
            in_play = sum(1 for x in gs.zones.battlefield if x.is_land())
            if c.name == TROLL and in_play < 4 and gs.mana_pool.can_pay("{1}", 1):
                gs.mana_pool.pay("{1}", 1)
                gs.zones.hand.remove(c)
                gs.zones.graveyard.append(c)
                land = next((x for x in gs.zones.library
                             if x.is_land() and "swamp" in (x.type_line or "").lower()), None)
                if land is not None:
                    gs.zones.library.remove(land)
                    gs.zones.hand.append(land)
                    if not gs.land_played:
                        gs.play_land(land)
                        gs.tap_lands()

        # Discard first on turns 1-2, then removal on what matters, then the creatures.
        if gs.turn <= 2:
            self._discard_spells(gs, opponent)
        self._removal(gs, opponent)
        for name in CREATURES:
            for c in list(gs.zones.hand):
                if c.name == name and self._cast(gs, c):
                    self._entered(gs, c)
        self._discard_spells(gs, opponent)
        self._burn(gs, opponent)
        self._spellbomb(gs, opponent)
        self._free_cards(gs)
        self._refresh(gs)

    def _free_cards(self, gs):
        """Mishra's Bauble (an artifact for the graveyard, a card) and Street Wraith
        (cycling: pay 2 life)."""
        # Until nothing is left: a Bauble drawn off a Bauble is free as well.
        again = True
        while again:
            again = False
            for c in list(gs.zones.hand):
                if c.name == BAUBLE and self._cast(gs, c):
                    if c in gs.zones.battlefield:
                        gs.zones.battlefield.remove(c)
                        gs.zones.graveyard.append(c)
                    gs.zones.draw(1)
                    again = True
                elif c.name == WRAITH and gs.life > 8:
                    gs.life -= 2
                    gs.zones.hand.remove(c)
                    gs.zones.graveyard.append(c)
                    gs.zones.draw(1)
                    gs._log("  Street Wraith: cycle (2 life)")
                    again = True

    def _spellbomb(self, gs, opponent):
        """Nihil Spellbomb {1}: with mana left over it is an artifact for the graveyard,
        a card ({B} when it is sacrificed), and the opponent's graveyard is exiled."""
        for c in list(gs.zones.hand):
            if c.name == SPELLBOMB and gs.mana_pool.can_pay("{1}{B}", 2) and self._cast(gs, c):
                gs.mana_pool.pay("{B}", 1)
                if c in gs.zones.battlefield:
                    gs.zones.battlefield.remove(c)
                    gs.zones.graveyard.append(c)
                if opponent is not None:
                    opponent.zones.exile.extend(opponent.zones.graveyard)
                    opponent.zones.graveyard[:] = []
                gs.zones.draw(1)
                gs._log("  Nihil Spellbomb: exile their graveyard, draw")

    def _entered(self, gs, card):
        if card.name == MANIPULATOR:
            for _ in range(3):
                if gs.zones.library:
                    gs.zones.graveyard.append(gs.zones.library.pop(0))
        elif card.name == FOMO:
            hand = list(gs.zones.hand)
            if hand:
                # a land beyond the fourth, else the most expensive card
                in_play = sum(1 for x in gs.zones.battlefield if x.is_land())
                spare = [c for c in hand if c.is_land()] if in_play >= 3 else []
                pick = spare[0] if spare else max(hand, key=lambda c: getattr(c, "cmc", 0))
                gs.zones.hand.remove(pick)
                gs.zones.graveyard.append(pick)
            gs.zones.draw(1)
        elif card.name == PHOENIX:
            card.summoning_sickness = False          # haste
        self._refresh(gs)

    def _removal(self, gs, opponent):
        if opponent is None:
            return
        for c in list(gs.zones.hand):
            if c.name == HEAT:
                victim = self._target(opponent, max_toughness=6 if self._delirium(gs) else 2)
                if victim is not None and self._cast(gs, c):
                    self._kill(gs, opponent, victim, HEAT)
            elif c.name == PUSH:
                victim = self._target(opponent, max_mv=2)
                if victim is not None and self._cast(gs, c):
                    self._kill(gs, opponent, victim, PUSH)
            elif c.name == BOLT:
                victim = self._target(opponent, max_toughness=3)
                if victim is not None and self._cast(gs, c):
                    self._kill(gs, opponent, victim, BOLT)

    def _burn(self, gs, opponent):
        """Lightning Bolt at the face once it is the last points, or with nothing to shoot."""
        life = opponent.life if opponent is not None else 20 - gs.damage_dealt
        bolts = [c for c in gs.zones.hand if c.name == BOLT]
        no_targets = opponent is None or self._target(opponent, max_toughness=3) is None
        if bolts and (life <= 3 * len(bolts) or (no_targets and gs.turn >= 4)):
            for c in bolts:
                if self._cast(gs, c):
                    self._burn_face(gs, opponent, 3)
                    gs._log("  Lightning Bolt: 3 to the face")

    def _discard_spells(self, gs, opponent):
        if opponent is None:
            return
        for c in list(gs.zones.hand):
            if c.name not in (THOUGHTSEIZE, WHISPERS) or not opponent.zones.hand:
                continue
            if c.name == THOUGHTSEIZE and gs.life <= 6:
                continue
            if not self._cast(gs, c):
                continue
            n = 1
            if c.name == THOUGHTSEIZE:
                gs.life -= 2
            elif self._delirium(gs):
                n = 2
            for _ in range(n):
                pool = [x for x in opponent.zones.hand if not x.is_land()] or list(opponent.zones.hand)
                if not pool:
                    break
                victim = max(pool, key=lambda x: getattr(x, "cmc", 0))
                opponent.zones.hand.remove(victim)
                opponent.zones.graveyard.append(victim)
                gs._log(f"  {c.name}: discard {victim.name}")

    # ------------------------------------------------------------------ combat
    def declare_attackers(self, gs, opponent):
        self._refresh(gs)
        attackers = [c for c in gs.zones.battlefield
                     if _is_creature(c) and not getattr(c, "summoning_sickness", False)
                     and not getattr(c, "tapped", False) and safe_power(c) > 0]
        # Fear of Missing Out with delirium: untap a creature, one more combat phase.
        if (attackers and self._delirium(gs) and any(c.name == FOMO for c in attackers)
                and opponent is not None
                and not any(_is_creature(c) for c in opponent.zones.battlefield)):
            extra = max(safe_power(c) for c in attackers)
            opponent.life -= extra
            gs._log(f"  Fear of Missing Out: extra combat, {extra} more")
        return attackers

    def declare_blockers(self, gs, opponent, attackers):
        self._refresh(gs)
        return MatchAPL.declare_blockers(self, gs, opponent, attackers)

    def respond_to_spell(self, gs, opponent, spell):
        return None

    def end_step_actions(self, gs, opponent):
        pass
