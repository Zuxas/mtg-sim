"""
apl/mono_green_landfall_standard_match.py — Match-aware Mono Green Landfall APL (Standard)

Mono Green Landfall deck:
1. T1 Llanowar Elves (mana dork) to ramp
2. Landfall creatures grow with each land drop
3. Fabled Passage, Escape Tunnel, Promising Vein = sacrifice for extra landfall triggers
4. Earthbender Ascension generates tokens on landfall
5. Meltstrider's Resolve as pump spell
6. Ba Sing Se as utility land
"""
from typing import Optional
from data.card import Card, Tag
from engine.game_state import GameState
from apl.match_apl import MatchAPL
from engine.match_state import safe_power, safe_toughness

# Card name constants
LLANOWAR_ELVES        = "Llanowar Elves"
BADGERMOLE_CUB        = "Badgermole Cub"
ICETILL_EXPLORER      = "Icetill Explorer"
SAZHS_CHOCOBO         = "Sazh's Chocobo"
MIGHTFORM_HARMONIZER  = "Mightform Harmonizer"
EARTHBENDER_ASCENSION = "Earthbender Ascension"
MELTSTRIDERS_RESOLVE  = "Meltstrider's Resolve"
SAPLING_NURSERY       = "Sapling Nursery"
BA_SING_SE            = "Ba Sing Se"
FABLED_PASSAGE        = "Fabled Passage"
ESCAPE_TUNNEL         = "Escape Tunnel"
PROMISING_VEIN        = "Promising Vein"

MANA_DORKS = {LLANOWAR_ELVES}
SACRIFICE_LANDS = {FABLED_PASSAGE, ESCAPE_TUNNEL, PROMISING_VEIN}
LANDFALL_CREATURES = {BADGERMOLE_CUB, ICETILL_EXPLORER, SAZHS_CHOCOBO,
                      MIGHTFORM_HARMONIZER}


class MonoGreenLandfallStandardMatchAPL(MatchAPL):
    ARCHETYPE = "ramp"
    # Sideboard plans from Decktionary in-depth guide (Mar 2026) -- Mono Green specific
    # Icetill Explorer = "essential card in the deck" -- never cut
    # Sapling Nursery = critical vs board-focused matchups; cut vs spell-heavy decks
    # Harmonizer standalone = "not particularly impactful"; only good in combination with Icetill+fetches
    # Key combo: Icetill + fetches + Harmonizer = up to 32 damage; trigger order: Chocobo/Ascension counters FIRST
    SB_PLANS = {
        "combo": (
            # vs Izzet Lessons: Torpor Orb shuts ETBs (Gran-Gran, Monument); cut Badgermole Cub
            ["Torpor Orb", "Torpor Orb", "Torpor Orb",
             "Mossborn Hydra", "Mossborn Hydra",
             "Sandman, Shifting Scoundrel"],
            ["Badgermole Cub", "Badgermole Cub", "Badgermole Cub", "Badgermole Cub",
             "Archdruid's Charm", "Mightform Harmonizer"],
        ),
        "tempo": (
            # vs Spellementals: Meltstrider's Resolve counters removal; Origin of Metalbending
            ["Meltstrider's Resolve", "Meltstrider's Resolve", "Meltstrider's Resolve",
             "Mossborn Hydra", "Mossborn Hydra",
             "Origin of Metalbending", "Origin of Metalbending"],
            ["Sapling Nursery", "Sapling Nursery", "Sapling Nursery", "Sapling Nursery",
             "Fecund Greenshell", "Esper Origins", "Esper Origins"],
        ),
        "midrange": (
            # vs Dimir Midrange: Torpor Orb + Meltstrider + Mossborn; cut slow engines
            ["Torpor Orb", "Torpor Orb", "Torpor Orb",
             "Meltstrider's Resolve", "Meltstrider's Resolve", "Meltstrider's Resolve",
             "Mossborn Hydra", "Mossborn Hydra", "Pawpatch Formation"],
            ["Fecund Greenshell",
             "Sapling Nursery", "Sapling Nursery", "Sapling Nursery", "Sapling Nursery",
             "Archdruid's Charm", "Archdruid's Charm",
             "Esper Origins", "Esper Origins"],
        ),
        "control": (
            # vs Control variants: Surrak (uncounterable) + Sandman; cut Mossborn (bad vs sweepers)
            ["Surrak, Elusive Hunter", "Sandman, Shifting Scoundrel", "Pawpatch Formation"],
            ["Mossborn Hydra", "Mossborn Hydra", "Mightform Harmonizer"],
        ),
        "ramp": (
            # vs Mirror / Mono Green: Mossborn Hydra closes fast; cut slow engines
            ["Mossborn Hydra", "Mossborn Hydra", "Mossborn Hydra", "Mossborn Hydra",
             "Surrak, Elusive Hunter"],
            ["Sapling Nursery", "Sapling Nursery",
             "Mightform Harmonizer", "Mightform Harmonizer", "Archdruid's Charm"],
        ),
    }
    name = "Mono Green Landfall (Standard)"
    win_condition_damage = 20
    max_turns = 10

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4:
            return True
        lands = sum(1 for c in hand if c.is_land())
        creatures = sum(1 for c in hand if c.has(Tag.CREATURE))
        has_ascension = any(c.name == EARTHBENDER_ASCENSION for c in hand)
        if lands < 2:
            return False
        if lands > 5:
            return False
        # Need lands for landfall + creatures or Ascension
        if creatures >= 1 or has_ascension:
            return True
        return mulligans >= 2

    def bottom(self, hand, n):
        lands = sorted([c for c in hand if c.is_land()], key=lambda c: c.name)
        spells = sorted([c for c in hand if not c.is_land()],
                        key=lambda c: -getattr(c, 'cmc', 0))
        # Keep 3-4 lands (we WANT lands for landfall), bottom excess spells first
        pool = spells + lands[4:]
        return pool[:n]

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase_match(self, gs: GameState, opponent: GameState):
        """Creatures first, so they see the landfall; then every land the turn
        allows; then whatever the new mana buys."""
        gs.tap_lands()
        plan, want_mana = self._spend_plan(gs)
        self._cast(gs, plan)                 # what the lands already out pay for
        self._land_drops(gs, want_mana, opponent)
        self._cast(gs, self._deployable(gs))
        self._cast_nursery(gs)

        # 7. Meltstrider's Resolve — Aura "Enchant creature you control.
        # When this Aura enters, enchanted creature fights up to one
        # target creature an opp controls. Enchanted creature gets
        # +0/+2 and can't be blocked by more than one creature."
        # Effect: fight an opp creature (winner is our biggest; if we
        # win the fight, opp creature dies), then our creature gets
        # +0/+2 and evasion.
        my_creatures = [x for x in gs.zones.battlefield
                        if not x.is_land() and x.has(Tag.CREATURE)]
        if my_creatures and opponent:
            opp_creatures = [x for x in opponent.zones.battlefield
                              if not x.is_land() and x.has(Tag.CREATURE)]
            for c in list(gs.zones.hand):
                if c.name == MELTSTRIDERS_RESOLVE and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    attacker = max(my_creatures, key=lambda x: safe_power(x))
                    gs.mana_pool.pay(c.mana_cost, c.cmc)
                    gs.zones.hand.remove(c)
                    # Put Aura on battlefield attached to attacker
                    gs.zones.battlefield.append(c)
                    c.turn_entered = gs.turn
                    # Fight: pick opp creature we can kill
                    target = None
                    for opp_cr in sorted(opp_creatures,
                                          key=lambda x: -safe_power(x)):
                        if safe_power(attacker) >= safe_toughness(opp_cr):
                            target = opp_cr
                            break
                    if target:
                        # Fight — both deal damage equal to power to each other
                        opp_dmg = safe_power(attacker)
                        my_dmg = safe_power(target)
                        if opp_dmg >= safe_toughness(target):
                            opponent.zones.battlefield.remove(target)
                            opponent.zones.graveyard.append(target)
                            gs._log(f"  Meltstrider's Resolve: {attacker.name}"
                                    f" fights, kills {target.name}")
                        if my_dmg >= safe_toughness(attacker) + 2:  # +0/+2 Aura
                            # Attacker dies too
                            gs.zones.battlefield.remove(attacker)
                            gs.zones.graveyard.append(attacker)
                            gs._log(f"    (attacker {attacker.name} dies)")
                    # +0/+2 + evasion pump applied as +1 counter proxy
                    if attacker in gs.zones.battlefield:
                        attacker.counters = (attacker.counters or 0) + 1
                        gs._log(f"    {attacker.name}: +1 counter (Aura pump)")
                    break

        # 8. Any remaining creatures
        for c in list(gs.zones.hand):
            if c.has(Tag.CREATURE) and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)

    def _try_removal(self, gs: GameState, opponent: GameState):
        """Green has limited removal — use Meltstrider's Resolve as combat trick.
        Try to fight/bite if available, otherwise skip."""
        # Green decks rely on combat for removal, not spells
        pass

    def declare_attackers(self, gs, opponent):
        attackers = []
        for c in gs.zones.battlefield:
            if c.is_land():
                continue
            if getattr(c, 'summoning_sickness', False):
                continue
            if getattr(c, 'tapped', False):
                continue
            if c.has(Tag.CREATURE):
                attackers.append(c)
        return attackers

    # Blocking is the MatchAPL default (optimal_blocking): take a block that
    # kills the attacker for free or trades up, chump only to survive, and
    # otherwise keep racing. The deck used to refuse every block.

    def respond_to_spell(self, gs, opponent, spell):
        return None

    def end_step_actions(self, gs, opponent):
        pass

    def _cast_nursery(self, gs):
        """Sapling Nursery: affinity for Forests ({1} less per Forest you
        control). Set the reduction on the pool, cast, reset (the
        affinity_match.py pattern)."""
        forest_count = sum(
            1 for x in gs.zones.battlefield
            if x.is_land() and "forest" in (x.type_line or "").lower()
        )
        prev_cr = gs.mana_pool.cost_reduction
        gs.mana_pool.cost_reduction = max(prev_cr, forest_count)
        for c in list(gs.zones.hand):
            if c.name == SAPLING_NURSERY and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)
                break
        gs.mana_pool.cost_reduction = prev_cr

    # ── sequencing ───────────────────────────────────────────────────────
    # Cast order when mana is short: the engine pieces before the bodies.
    _ORDER = (ICETILL_EXPLORER, EARTHBENDER_ASCENSION, SAZHS_CHOCOBO, BADGERMOLE_CUB,
              MIGHTFORM_HARMONIZER, LLANOWAR_ELVES)

    def _deployable(self, gs):
        """Permanents in hand we would cast, engine pieces first. Sapling
        Nursery (affinity) and Meltstrider's Resolve (needs a target) are
        cast by their own code."""
        rank = {n: i for i, n in enumerate(self._ORDER)}
        cards = [c for c in gs.zones.hand
                 if c.name in rank or (c.has(Tag.CREATURE) and not c.is_land())]
        return sorted(cards, key=lambda c: rank.get(c.name, len(rank)))

    def _tunnel_target(self, gs, opponent):
        """Which creature Escape Tunnel's second ability should target, or
        None to use its first ability (fetch a basic) instead.

        RULES: "{T}, Sacrifice this land: Target creature with power 2 or
        less can't be blocked this turn." Any creature with power 2 or less
        is a legal target.
        CHOICE: the Tunnel is sacrificed for either ability, so this pilot
        gives up the basic and its landfall only when the unblockable attack
        wins the game on the spot. Declining a legal target is strategy, not
        a restriction on the card."""
        # RULES -- legal targets: creatures with power 2 or less.
        legal = [c for c in gs.escape_tunnel_targets() if safe_power(c) <= 2]
        # CHOICE -- of those, the ones that can attack this turn.
        ready = [c for c in legal
                 if not c.tapped and not getattr(c, "summoning_sickness", False)]
        # CHOICE -- unblockable only matters if something could block.
        if opponent is None or not any(
                c.has(Tag.CREATURE) and not c.tapped
                for c in opponent.zones.battlefield):
            return None
        # CHOICE -- and only when it is lethal; otherwise fetch the basic.
        # ponytail: lethal-only; race-math use needs a combat forecast.
        lethal = [c for c in ready if safe_power(c) >= opponent.life]
        return max(lethal, key=safe_power, default=None)

    def _gives_mana_now(self, gs, land):
        """Would playing this land add a mana this turn?"""
        if land.name == ESCAPE_TUNNEL:
            return False
        if land.name == FABLED_PASSAGE:          # its basic is tapped under four lands
            return gs.zones.count_lands_in_play() >= 3
        return True

    def _spend_plan(self, gs):
        """(cards to cast this turn, whether the land must give mana).

        Greedy, biggest first, against the mana on hand and against one more.
        If the extra mana buys more, the first land play has to be a land that
        taps now, even though a fetch would give a second landfall.
        ponytail: one extra mana is all it looks ahead; a turn with two
        untapped land plays may leave a mana unspent."""
        def greedy(budget):
            picked = []
            for c in sorted(self._deployable(gs), key=lambda c: -c.cmc):
                if c.cmc <= budget:
                    picked.append(c)
                    budget -= c.cmc
            return picked

        pool = gs.mana_pool.total()
        now = greedy(pool)
        if any(self._gives_mana_now(gs, l) for l in gs.playable_lands()):
            more = greedy(pool + 1)
            if sum(c.cmc for c in more) > sum(c.cmc for c in now):
                order = self._deployable(gs)
                return sorted(more, key=order.index), True
        return now, False

    def _cast(self, gs, cards):
        for c in cards:
            if c in gs.zones.hand and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)

    def _land_drops(self, gs, want_mana, opponent=None):
        """Play every land the turn allows (Icetill Explorer gives a second,
        and lets fetches come back from the graveyard). A fetch is two
        landfalls, so it goes first unless the turn needs the mana."""
        while True:
            lands = gs.playable_lands()
            if not lands:
                return
            fetches = [l for l in lands if l.name in (FABLED_PASSAGE, ESCAPE_TUNNEL)]
            taps = [l for l in lands if self._gives_mana_now(gs, l)]
            if want_mana and taps:
                # a Passage that untaps its basic is both
                pick = next((l for l in taps if l in fetches), taps[0])
                want_mana = False
            else:
                pick = (fetches or lands)[0]
            if pick.name == ESCAPE_TUNNEL:
                if not gs.play_land(pick, hold_fetch=True):
                    return
                sneak = self._tunnel_target(gs, opponent)
                if not (sneak and gs.escape_tunnel_unblockable(pick, sneak)):
                    gs.crack_fetch(pick)
            elif not gs.play_land(pick):
                return
            gs.tap_lands()
