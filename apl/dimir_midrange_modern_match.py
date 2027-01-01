"""
apl/dimir_midrange_modern_match.py -- Dimir Midrange (Modern) match pilot

Deck: decks/dimir_midrange_modern.txt -- a flash / draw-go list: Counterspell, Spell Snare,
Force of Negation, Subtlety, Fatal Push, Sheoldred's Edict, Orcish Bowmasters, Snapcaster
Mage, Wan Shi Tong, Librarian, Consult the Star Charts, Kaito, Bane of Nightmares.

Why this file exists: the registry pointed `dimirmidrange` at MurktideMatchAPL "as a proxy".
That pilot's keep() wants Ragavan, Dragon's Rage Channeler or Murktide Regent, none of which
this deck plays, so it mulliganed to four cards every game (2.1 mulligans a game, 2% wins
against Boros Energy in scripts/pilot_audit.py) and knew none of the deck's cards.

Game plan (how the deck is played):
  1. Own turn: land, then pass with mana up. Only sorcery-speed cards are cast here
     (Kaito, Pest Control), and creature removal when a creature is already hitting us.
  2. Opponent's turn: counter what matters (inherited on-stack counter logic), kill the
     best attacker before combat (Fatal Push, Sheoldred's Edict).
  3. Opponent's end step: spend what is left on flash cards -- Consult the Star Charts,
     Orcish Bowmasters, Wan Shi Tong, Snapcaster Mage, Subtlety, Sphinx's Revelation.
"""
from __future__ import annotations
from data.card import Tag
from engine.game_state import GameState
from engine.match_state import safe_power, safe_toughness, has_ward
from apl.aware_match_apl import AwareMatchAPL

COUNTERSPELL = "Counterspell"
SPELL_SNARE  = "Spell Snare"
FORCE_NEG    = "Force of Negation"
SUBTLETY     = "Subtlety"
PUSH         = "Fatal Push"
EDICT        = "Sheoldred's Edict"
PEST_CONTROL = "Pest Control"
BOWMASTERS   = "Orcish Bowmasters"
SNAPCASTER   = "Snapcaster Mage"
WAN_SHI_TONG = "Wan Shi Tong, Librarian"
CONSULT      = "Consult the Star Charts"
KAITO        = "Kaito, Bane of Nightmares"
CLING        = "Cling to Dust"
REVELATION   = "Sphinx's Revelation"
# The post-ban list (decks/dimir_midrange_postban_modern.txt) is a Psychic Frog deck: it
# taps on its own turn for cheap threats and discard, then holds up the rest.
THOUGHTSEIZE = "Thoughtseize"
FROG         = "Psychic Frog"
TAMIYO       = "Tamiyo, Inquisitive Student"
RIDDLER      = "Quantum Riddler"
MURKTIDE     = "Murktide Regent"
PREORDAIN    = "Preordain"
DROWN        = "Drown in the Loch"
STUPOR       = "Sink into Stupor"
# Sorcery-speed cards cast on our own turn, best first.
# Flash creatures are in the list too: held for the opponent's end step they sat in hand for
# turns (the mana held up was gone by then), so they are cast on our own turn like any threat.
PROACTIVE = (THOUGHTSEIZE, TAMIYO, FROG, BOWMASTERS, PREORDAIN, SNAPCASTER, KAITO, RIDDLER, CONSULT,
             WAN_SHI_TONG, SUBTLETY)

COUNTERS = {COUNTERSPELL, SPELL_SNARE, FORCE_NEG, SUBTLETY}
REMOVAL  = {PUSH, EDICT, DROWN}
FLASH_PLAYS = (CONSULT, BOWMASTERS, SNAPCASTER, CLING)      # cheap end-step plays, in order


def _creatures(gs):
    return [c for c in gs.zones.battlefield if not c.is_land() and c.has(Tag.CREATURE)]


class DimirMidrangeModernMatchAPL(AwareMatchAPL):
    name = "Dimir Midrange"
    ARCHETYPE = "control"

    win_condition_damage = 20
    max_turns = 25

    # Counters go through the engine's counter window (engine/counter_resolver.py), which
    # knows the free modes of Force of Negation and Subtlety. The on-stack path was tried
    # first: against Boros Energy it countered in 8% of games.
    WANTS_PRIORITY_STACK = False
    COUNTER_COST  = 2
    COUNTER_CARDS = COUNTERS

    # Read by AwareMatchAPL._kill_with_removal for cards it dispatches itself. Fatal Push
    # and Sheoldred's Edict have conditions that table cannot express, so they are cast by
    # _remove() below and the table stays empty.
    MATCH_REMOVAL = {}
    MATCH_EXILE  = set()
    MATCH_BOUNCE = set()
    MATCH_WIPES  = {PEST_CONTROL}

    # ---- Mulligan ----------------------------------------------------------
    def main_phase2(self, gs):
        """Nothing: the main phase casts what this deck wants on its own turn. The
        inherited default emptied the hand after combat (removal and blink spells with
        no target)."""

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 5:
            return True
        lands = sum(1 for c in hand if c.is_land())
        if lands < 2 or lands > 5:
            return False
        spells = len(hand) - lands
        return spells >= 2 or mulligans >= 1

    def bottom(self, hand, n):
        lands = sorted((c for c in hand if c.is_land()), key=lambda c: c.name)
        spells = sorted((c for c in hand if not c.is_land()), key=lambda c: -getattr(c, "cmc", 0))
        return (lands[4:] + spells)[:n]         # keep up to four lands, bottom the top end

    # ---- Mana --------------------------------------------------------------
    # No reserve_mana of its own: main_phase_match decides what stays untapped. "Pass with
    # everything up" before it cost about two points against each of four opponents
    # (scripts/pilot_ablate.py, 300 games, same seeds).

    # ---- Own turn ----------------------------------------------------------
    def main_phase_match(self, gs: GameState, opponent: GameState):
        self._opp_gs = opponent
        self._play_land_if_able(gs)
        lands = sum(1 for c in gs.zones.battlefield if c.is_land())
        hand = {c.name for c in gs.zones.hand}
        opp_creatures = _creatures(opponent) if opponent is not None else []

        # Sorcery-speed plays are the only reason to tap on our own turn.
        small = [c for c in opp_creatures if getattr(c, "cmc", 0) <= 1]
        want_pest = PEST_CONTROL in hand and len(small) >= 2
        want_kaito = KAITO in hand and lands >= 4 and not any(safe_power(c) >= 3 for c in opp_creatures)
        under_attack = any(not getattr(c, "summoning_sickness", False) for c in opp_creatures)
        if want_pest or want_kaito or (under_attack and hand & REMOVAL):
            gs.mana_reserve = 0
        else:
            # Tap only what the proactive cards need; the rest stays up for the opponent's turn.
            # Keep two lands up for a Counterspell in hand once we have four lands.
            hold = 2 if (lands >= 4 and hand & {COUNTERSPELL, DROWN}) else 0
            budget = lands - hold
            # If any proactive card fits the budget, tap the whole budget. Adding costs up
            # card by card in list order left a Psychic Frog in hand for five turns: the
            # one-mana Thoughtseize was counted first, then one land of the wrong colour
            # was tapped and neither was cast.
            def cost(c):
                return 2 if c.name == RIDDLER and lands < 5 else int(getattr(c, "cmc", 0) or 0)   # warp {1}{U}
            playable = [c for c in gs.zones.hand if c.name in PROACTIVE
                        and (c.name != KAITO or want_kaito) and cost(c) <= budget]
            spend = budget if playable else 0
            gs.mana_reserve = max(0, lands - spend)
        gs.tap_lands()

        if want_pest:
            self._pest_control(gs, opponent)
        if under_attack and opponent is not None:
            self._remove_best(gs, opponent)
        for name in PROACTIVE:
            if name == KAITO and not want_kaito:
                continue
            if name == THOUGHTSEIZE and (opponent is None or not opponent.zones.hand or gs.life <= 6):
                continue
            for c in list(gs.zones.hand):
                if c.name != name:
                    continue
                if name == SUBTLETY:
                    if gs.mana_pool.total() >= 4:         # hard cast, as a 3/3 flash flier
                        keep = gs.resolved_by_pilot
                        gs.resolved_by_pilot = frozenset(keep) | {SUBTLETY}
                        try:
                            gs.cast_spell(c)
                        finally:
                            gs.resolved_by_pilot = keep
                elif gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    gs.cast_spell(c)
                elif name == RIDDLER:
                    gs.cast_spell_warp(c)                 # Warp {1}{U}: draw now, recast later
        self._cast_murktide(gs)

    def main_phase(self, gs: GameState):
        self.main_phase_match(gs, None)

    def _grow_frog(self, gs: GameState, frogs):
        """Psychic Frog: 'Discard a card: put a +1/+1 counter on this creature.' Lands
        beyond the sixth are the cards this deck can spare."""
        if not frogs:
            return
        in_play = sum(1 for c in gs.zones.battlefield if c.is_land())
        lands = [c for c in gs.zones.hand if c.is_land()]
        for c in lands[max(0, 6 - in_play):][:2]:
            gs.zones.hand.remove(c)
            gs.zones.graveyard.append(c)
            frogs[0].counters += 1
            gs._log(f"  Psychic Frog: discard {c.name} (+1/+1 counter)")

    def declare_attackers(self, gs: GameState, opponent: GameState):
        attackers = super().declare_attackers(gs, opponent)
        self._grow_frog(gs, [a for a in attackers if a.name == FROG])
        return attackers

    def declare_blockers(self, gs: GameState, opponent: GameState, attackers):
        if attackers:
            self._grow_frog(gs, [c for c in gs.zones.battlefield
                                 if c.name == FROG and not getattr(c, "tapped", False)])
        return super().declare_blockers(gs, opponent, attackers)

    # ---- Opponent's turn ---------------------------------------------------
    def pre_combat_instant(self, gs: GameState, opponent: GameState):
        """Kill the best creature that can attack this turn."""
        self._remove_best(gs, opponent)

    def end_step_actions(self, gs: GameState, opponent: GameState):
        """Spend the mana we held up on flash cards."""
        # Wan Shi Tong for as much as we can afford (X >= 2 so he draws a card).
        for c in list(gs.zones.hand):
            if c.name == WAN_SHI_TONG and gs.mana_pool.total() >= 4:
                gs.cast_spell(c)
                break
        for c in list(gs.zones.hand):
            if c.name == REVELATION and gs.mana_pool.total() >= 6:
                gs.cast_spell(c)
                break
        for name in FLASH_PLAYS:
            while self._cast_by_name(gs, name):
                pass
        # Subtlety as a 3/3 flash flier once the cheap plays are done. Its trigger targets a
        # creature or planeswalker SPELL; at the end step there is none, so nothing happens.
        # (The engine handler tucks a creature that is already on the battlefield, which the
        # card cannot do, so it is switched off for this cast.)
        if gs.mana_pool.total() >= 4:
            keep = gs.resolved_by_pilot
            gs.resolved_by_pilot = frozenset(keep) | {SUBTLETY}
            try:
                self._cast_by_name(gs, SUBTLETY)
            finally:
                gs.resolved_by_pilot = keep

    # ---- Removal -----------------------------------------------------------
    def _remove_best(self, gs: GameState, opponent: GameState) -> bool:
        targets = [c for c in _creatures(opponent) if not has_ward(c)]
        if not targets:
            return False
        # A creature card before a token: it killed a 2/1 Cat Warrior token and left the
        # Guide of Souls and the Ajani that made it.
        targets.sort(key=lambda c: (getattr(c, "cmc", 0) >= 1, safe_power(c),
                                    getattr(c, "cmc", 0)), reverse=True)
        for best in targets:
            if safe_power(best) < 2 and getattr(best, "cmc", 0) < 1:
                return False                     # do not spend a card on a small token
            # The best creature can be out of Fatal Push's reach (mana value 3 or more);
            # the next one down is still worth the card.
            if self._remove(gs, opponent, best):
                return True
        return False

    def _remove(self, gs: GameState, opponent: GameState, target) -> bool:
        """Fatal Push if it can hit `target`, else Sheoldred's Edict."""
        for c in list(gs.zones.hand):
            if c.name == PUSH and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                # ponytail: revolt (mana value 4 or less) is not tracked; Push is treated as
                # mana value 2 or less only. Track "a permanent left this turn" to add it.
                if getattr(target, "cmc", 0) <= 2:
                    return self._resolve_kill(gs, opponent, c, target)
        for c in list(gs.zones.hand):
            if c.name == DROWN and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                if getattr(target, "cmc", 0) <= len(opponent.zones.graveyard):
                    return self._resolve_kill(gs, opponent, c, target)
        for c in list(gs.zones.hand):
            if c.name == EDICT and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                # The opponent chooses: they give up their cheapest nontoken creature.
                nontoken = [t for t in _creatures(opponent) if "Token" not in t.name]
                if not nontoken:
                    return False
                victim = min(nontoken, key=lambda t: (getattr(t, "cmc", 0), safe_power(t)))
                return self._resolve_kill(gs, opponent, c, victim)
        return False

    def _resolve_kill(self, gs, opponent, spell, victim) -> bool:
        gs.mana_pool.pay(spell.mana_cost, spell.cmc)
        gs.zones.hand.remove(spell)
        gs.zones.graveyard.append(spell)
        gs.noncreature_spells_this_turn += 1
        if victim in opponent.zones.battlefield:
            opponent.zones.battlefield.remove(victim)
            opponent.zones.graveyard.append(victim)
        gs._log("  %s -> kills %s" % (spell.name, victim.name))
        return True

    def _cast_murktide(self, gs: GameState):
        """Murktide Regent {5}{U}{U}, delve: each card exiled from our graveyard pays {1}.
        It enters with a +1/+1 counter for each instant and sorcery exiled."""
        for c in list(gs.zones.hand):
            if c.name != MURKTIDE:
                continue
            delve = min(len(gs.zones.graveyard), 5)
            if delve < 3 or not gs.mana_pool.can_pay("{U}{U}", 2) or gs.mana_pool.total() < 7 - delve:
                return
            gs.mana_pool.pay("{U}{U}", 2)
            rest = 5 - delve
            if rest:
                gs.mana_pool.pay("{%d}" % rest, rest)
            spells = 0
            for _ in range(delve):
                x = gs.zones.graveyard.pop(0)
                spells += 1 if (x.has(Tag.INSTANT) or x.has(Tag.SORCERY)) else 0
                gs.zones.exile.append(x)
            gs.zones.hand.remove(c)
            gs.zones.battlefield.append(c)
            c.turn_entered = gs.turn
            c.summoning_sickness = True
            c.counters = (c.counters or 0) + spells
            gs._log("  Murktide Regent: delve %d, %d counters" % (delve, spells))
            return

    def _pest_control(self, gs: GameState, opponent: GameState):
        for c in list(gs.zones.hand):
            if c.name == PEST_CONTROL and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.mana_pool.pay(c.mana_cost, c.cmc)
                gs.zones.hand.remove(c)
                gs.zones.graveyard.append(c)
                gs.noncreature_spells_this_turn += 1
                n = 0
                for side in (opponent, gs):
                    for p in list(side.zones.battlefield):
                        if not p.is_land() and getattr(p, "cmc", 0) <= 1:
                            side.zones.battlefield.remove(p)
                            side.zones.graveyard.append(p)
                            n += 1
                gs._log("  Pest Control: destroyed %d permanents" % n)
                return

    # ---- Helpers -----------------------------------------------------------
    def _cast_by_name(self, gs: GameState, name: str) -> bool:
        for c in list(gs.zones.hand):
            if c.name == name and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                return bool(gs.cast_spell(c)) or c not in gs.zones.hand
        return False

    def _play_land_if_able(self, gs: GameState):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played:
            return

        first_turn = sum(1 for c in gs.zones.battlefield if c.is_land()) == 0

        def score(c):
            n = c.name.lower()
            tapped = "archive" in n or "sewers" in n          # surveil lands enter tapped
            fetch = "delta" in n or "strand" in n             # the engine fetches a tapped surveil land
            if first_turn:                                     # nothing to cast on turn 1: take the tapped land now
                return 0 if (tapped or fetch) else 2
            if "field of ruin" in n:
                return 4
            if tapped:
                return 3
            if fetch:
                return 2
            return 0                                           # untapped land: mana up this turn

        gs.play_land(min(lands, key=score))
