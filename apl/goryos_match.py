"""
apl/goryos_match.py — Oracle-audited Goryo's Vengeance APL (Modern)

Playbook engines:
A. Goryo's + Ephemerate — reanimate legendary, blink to keep permanently
   Key: Goryo's gives haste + exile at end step. Ephemerate BEFORE end step = keeps it.
B. Solitude + Ephemerate — free evoke exile + blink (same as Blink deck)
C. Psychic Frog — alt clock + discard outlet for reanimation targets

Combo line: Atraxa/Griselbrand in GY → Goryo's ({1}{B}) → Ephemerate ({W}) → permanent 7/7
"""
from typing import Optional
from data.card import Card, Tag
from engine.game_state import GameState
from apl.match_apl import MatchAPL
from engine.match_state import safe_power, safe_toughness
from engine.zones import leave_battlefield

ATRAXA    = "Atraxa, Grand Unifier"
GRISELBRAND = "Griselbrand"
ULAMOG_D  = "Ulamog, the Defiler"
PSYCHIC   = "Psychic Frog"
SOLITUDE  = "Solitude"
QUANTUM   = "Quantum Riddler"
GORYOS    = "Goryo's Vengeance"
EPHEMERATE = "Ephemerate"
THOUGHTSEIZE = "Thoughtseize"
PRISMATIC = "Prismatic Ending"
FATAL     = "Fatal Push"
MENDING   = "Faithful Mending"

REANIMATE_TARGETS = {ATRAXA, GRISELBRAND, ULAMOG_D}
REMOVAL = {SOLITUDE, PRISMATIC, FATAL}
COMBO_SPELLS = {GORYOS, EPHEMERATE, MENDING}   # cast only by the pilot's own path


class GoryosMatchAPL(MatchAPL):
    name = "Goryos Vengeance"
    win_condition_damage = 20
    max_turns = 12

    def __init__(self):
        self._combo_assembled = False
        self._ephemerate_rebounds = 0   # one per resolved Ephemerate exiled with rebound
        self._goryo_exiles = []    # each creature a Goryo's must exile at our end step
        self._eph_value_blink = False

    def keep(self, hand, mulligans, on_play):
        """Snap keep: Goryo's + Atraxa/Griselbrand + Ephemerate. Or Psychic Frog + discard fuel."""
        if len(hand) <= 4: return True
        lands = sum(1 for c in hand if c.is_land())
        has_goryos = any(c.name == GORYOS for c in hand)
        has_target = any(c.name in REANIMATE_TARGETS for c in hand)
        has_eph = any(c.name == EPHEMERATE for c in hand)
        has_frog = any(c.name == PSYCHIC for c in hand)
        has_solitude = any(c.name == SOLITUDE for c in hand)
        threats = sum(1 for c in hand if c.name in (PSYCHIC, QUANTUM, SOLITUDE))

        if lands == 0: return False
        if has_goryos and has_target and lands >= 2: return True  # combo hand
        if has_goryos and has_target and has_eph: return True  # full combo
        if has_frog and has_target and lands >= 2: return True  # discard Atraxa, play Frog
        if threats >= 2 and lands >= 2: return True  # fair game
        if has_solitude and has_eph and lands >= 2: return True  # Solitude combo
        return mulligans >= 2

    def bottom(self, hand, n):
        lands = sorted([c for c in hand if c.is_land()], key=lambda c: c.name)
        spells = sorted([c for c in hand if not c.is_land()],
                        key=lambda c: -getattr(c, 'cmc', 0))
        return (lands[3:] + spells)[:n]

    def main_phase(self, gs): self.main_phase_match(gs, None)

    def main_phase_match(self, gs, opponent):
        self._play_land_if_able(gs)
        gs.tap_lands()
        avail = gs.mana_pool.total()

        # Ephemerate Rebound
        rebounds, self._ephemerate_rebounds = self._ephemerate_rebounds, 0
        for _ in range(rebounds):
            self._blink_best_etb(gs, opponent)

        # 1. Thoughtseize ({B}) — take opponent's best card + see hand
        for c in list(gs.zones.hand):
            if c.name == THOUGHTSEIZE and avail >= 1 and gs.mana_pool.can_pay("{B}", 1):
                gs.mana_pool.pay("{B}", 1)
                gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                gs.life -= 2  # Thoughtseize costs 2 life
                if opponent and opponent.zones.hand:
                    best = max(opponent.zones.hand, key=lambda x: getattr(x, 'cmc', 0))
                    opponent.zones.hand.remove(best)
                    opponent.zones.graveyard.append(best)
                    gs._log(f"  Thoughtseize: take {best.name} (-2 life)")
                avail = gs.mana_pool.total()
                break

        # 2. Solitude EVOKE — free creature exile (pitch white card)
        if opponent:
            opp_threats = [c for c in opponent.zones.battlefield
                          if not c.is_land() and c.has(Tag.CREATURE) and safe_power(c) >= 2]
            if opp_threats:
                for c in list(gs.zones.hand):
                    if c.name == SOLITUDE:
                        white_cards = [x for x in gs.zones.hand if x != c and not x.is_land()
                                      and 'W' in (getattr(x, 'colors', []) or [])]
                        if white_cards:
                            pitch = white_cards[0]
                            gs.zones.hand.remove(pitch); gs.zones.exile.append(pitch)
                            gs.zones.hand.remove(c)
                            target = max(opp_threats, key=lambda x: safe_power(x))
                            if target in opponent.zones.battlefield:
                                opponent.zones.battlefield.remove(target)
                                opponent.zones.exile.append(target)
                                opponent.life += safe_power(target)
                            gs._log(f"  Solitude EVOKE: exile {target.name}")
                            # Ephemerate to keep Solitude + double exile
                            # Oracle (Ephemerate): {W}, exile creature you control, return EOT.
                            # Oracle (Solitude ETB): exile target + controller gains life = power.
                            eph = next((x for x in gs.zones.hand if x.name == EPHEMERATE), None)
                            if eph and avail >= 1 and gs.mana_pool.can_pay("{W}", 1):
                                gs.mana_pool.pay("{W}", 1)
                                gs.zones.hand.remove(eph); gs.zones.exile.append(eph)
                                self._ephemerate_rebounds += 1
                                gs.zones.battlefield.append(c)
                                c.turn_entered = gs.turn; c.summoning_sickness = True
                                opp2 = [x for x in opponent.zones.battlefield
                                       if not x.is_land() and x.has(Tag.CREATURE)]
                                if opp2:
                                    t2 = max(opp2, key=lambda x: safe_power(x))
                                    opponent.zones.battlefield.remove(t2)
                                    opponent.zones.exile.append(t2)
                                    opponent.life += safe_power(t2)  # oracle: controller gains life = power
                                    gs._log(f"  Ephemerate Solitude: exile {t2.name} (+{safe_power(t2)} life)")
                            else:
                                gs.zones.graveyard.append(c)
                            break

        # 3. Faithful Mending ({W}{U}) — the deck's discard outlet (#139).
        # Cast normally; the pilot resolves it (the engine handler discards
        # lands first, never the Atraxa we want in the graveyard).
        if not any(c.name in REANIMATE_TARGETS for c in gs.zones.graveyard):
            self._cast_mending(gs)

        # 4. THE COMBO: Goryo's Vengeance ({1}{B}) + Ephemerate
        self._combo(gs)
        avail = gs.mana_pool.total()

        # Ephemerate drawn off Atraxa (or left over): rescue a Goryo's creature
        self._cast_ephemerate(gs, value_blink=False)
        avail = gs.mana_pool.total()

        # 4. Psychic Frog ({U}{B}) — discard outlet + flying clock
        for c in list(gs.zones.hand):
            if c.name == PSYCHIC and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)
                # Discard a reanimation target to GY for Goryo's
                targets_in_hand = [x for x in gs.zones.hand if x.name in REANIMATE_TARGETS]
                if targets_in_hand:
                    t = targets_in_hand[0]
                    gs.zones.hand.remove(t); gs.zones.graveyard.append(t)
                    gs._log(f"  Psychic Frog: discard {t.name} to GY (Goryo's setup)")
                avail = gs.mana_pool.total()
                break

        # 5. Quantum Riddler ({3}{U}{U}) — 4/6 flying, draw 1 (static: +1 draw at <=1 hand)
        for c in list(gs.zones.hand):
            if c.name == QUANTUM and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)      # the engine handler draws the card; once
                gs._log(f"  Quantum Riddler: 4/6 flying, draw 1")
                break

        # 6. Removal
        if opponent:
            for c in list(gs.zones.hand):
                if c.name == FATAL and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    opp_cr = [x for x in opponent.zones.battlefield
                             if x.has(Tag.CREATURE) and not x.is_land() and getattr(x,'cmc',0) <= 2]
                    if opp_cr:
                        t = max(opp_cr, key=lambda x: safe_power(x))
                        gs.mana_pool.pay(c.mana_cost, c.cmc)
                        gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                        opponent.zones.battlefield.remove(t); opponent.zones.graveyard.append(t)
                        gs._log(f"  Fatal Push: kill {t.name}")
                    break

        # 7. Fill curve
        for c in list(gs.zones.hand):
            if c.has(Tag.CREATURE) and c.name not in REANIMATE_TARGETS:
                if gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    gs.cast_spell(c)

    def main_phase2(self, gs):
        """Postcombat: the combo spells take the same pilot path as main one
        (a generic cast would skip the end-step exile); cast-all never sees them."""
        if not any(c.name in REANIMATE_TARGETS for c in gs.zones.graveyard):
            self._cast_mending(gs)
        self._combo(gs)
        self._cast_ephemerate(gs, value_blink=True)
        self._cast_all_castable(gs)

    def _cheapest_castable(self, gs, tag_filter=None):
        candidates = [
            c for c in gs.zones.hand
            if not c.is_land() and c.name not in COMBO_SPELLS
            and gs.mana_pool.can_cast(c.mana_cost, c.cmc)
            and (tag_filter is None or c.has(tag_filter))
        ]
        return min(candidates, key=lambda c: c.cmc) if candidates else None

    def _combo(self, gs):
        """Goryo's Vengeance ({1}{B}) from the graveyard, then Ephemerate to
        keep the creature. Both go through gs.cast_spell (payment, counter
        window, High Noon, spell counts); the pilot supplies only the resolution."""
        gy_targets = [c for c in gs.zones.graveyard if c.name in REANIMATE_TARGETS]
        goryos = next((c for c in gs.zones.hand if c.name == GORYOS), None)
        if not (gy_targets and goryos and gs.mana_pool.can_pay("{1}{B}", 2)):
            return
        # Hold one mana that can pay Ephemerate's {W} so Goryo's generic does
        # not eat it (even with no Ephemerate in hand: Atraxa's ETB can draw
        # one), and put it back in the bucket it came from (Treasures are
        # left to the real cast).
        held = None
        if gs.mana_pool.can_pay("{1}{B}{W}", 3):
            held = next((b for b in ("W", "flex") if getattr(gs.mana_pool, b) > 0), None)
            if held:
                setattr(gs.mana_pool, held, getattr(gs.mana_pool, held) - 1)
        gs.pilot_resolvers[GORYOS] = self._resolve_goryos
        gs.cast_spell(goryos)
        if held:
            setattr(gs.mana_pool, held, getattr(gs.mana_pool, held) + 1)
        # ponytail: the real line is attack with haste, then Ephemerate in
        # response to the end-step exile trigger. Casting it here and
        # leaving the creature able to attack reaches the same board.
        self._cast_ephemerate(gs, value_blink=False)

    def _live_exiles(self, gs):
        return [c for c in self._goryo_exiles
                if any(b is c for b in gs.zones.battlefield)]

    def _ephemerate_target(self, gs, value_blink):
        """A Goryo's creature first (rescue it from the end-step exile); with
        value_blink, else our best ETB creature (Solitude, Atraxa, Riddler)."""
        live = self._live_exiles(gs)
        if live:
            return max(live, key=lambda x: getattr(x, 'cmc', 0))
        if value_blink:
            for name in (SOLITUDE, ATRAXA, QUANTUM):
                cr = next((c for c in gs.zones.battlefield if c.name == name), None)
                if cr:
                    return cr
        return None

    def _cast_ephemerate(self, gs, value_blink):
        """Ephemerate is cast only with a target the pilot chose. value_blink
        (postcombat) also blinks an ETB creature, as the generic cast did."""
        eph = next((x for x in gs.zones.hand if x.name == EPHEMERATE), None)
        if (eph is None or not gs.mana_pool.can_pay("{W}", 1)
                or self._ephemerate_target(gs, value_blink) is None):
            return
        self._eph_value_blink = value_blink
        gs.pilot_resolvers[EPHEMERATE] = self._resolve_ephemerate
        gs.cast_spell(eph)

    def _cast_mending(self, gs):
        """Cast through gs.cast_spell (payment, counter window, High Noon,
        spell counts); the pilot only supplies the resolution, so it picks
        the discards.
        ponytail: flashback {1}{W}{U} is not cast; add it when the graveyard
        copy matters."""
        mending = next((c for c in gs.zones.hand if c.name == MENDING), None)
        # cast only with no target in the graveyard, so it never takes mana from
        # a Goryo's that could already resolve this turn
        if not mending or not gs.mana_pool.can_pay("{W}{U}", 2):
            return
        gs.pilot_resolvers[MENDING] = self._resolve_mending
        gs.cast_spell(mending)

    def _resolve_goryos(self, gs, card):
        """Oracle: return target legendary creature card from your graveyard
        to the battlefield. It gains haste. Exile it at the beginning of the
        next end step."""
        gy_targets = [c for c in gs.zones.graveyard if c.name in REANIMATE_TARGETS]
        if not gy_targets:
            return   # no legal target left: fizzles
        target = max(gy_targets, key=lambda x: getattr(x, 'cmc', 0))
        gs.zones.graveyard.remove(target)
        gs.zones.battlefield.append(target)
        target.turn_entered = gs.turn; target.summoning_sickness = False  # haste!
        gs._log(f"  GORYO'S VENGEANCE: reanimate {target.name} (haste!)")
        self._combo_assembled = True
        self._goryo_exiles.append(target)
        self._atraxa_etb(gs, target)
        if target.name == GRISELBRAND and gs.life > 7:   # activated once: pay 7, draw 7
            gs.life -= 7; self._draw(gs, 7)
            gs._log(f"    Griselbrand: pay 7 life, draw 7")

    def _resolve_ephemerate(self, gs, card):
        """Oracle: exile target creature you control, then return it to the
        battlefield under its owner's control. Rebound. A blinked Goryo's
        creature re-enters as a new object, so only ITS exile is dropped;
        there is no engine blink path, so the ETB is re-fired by hand."""
        target = self._ephemerate_target(gs, self._eph_value_blink)
        if target is None:
            return   # no target: fizzles
        if card in gs.zones.graveyard:   # rebound: exile instead of graveyard
            gs.zones.graveyard.remove(card); gs.zones.exile.append(card)
            self._ephemerate_rebounds += 1
        rescued = any(c is target for c in self._goryo_exiles)
        self._goryo_exiles = [c for c in self._goryo_exiles if c is not target]
        if rescued:
            gs._log(f"    Ephemerate: {target.name} STAYS permanently (rebound next turn)")
            self._atraxa_etb(gs, target)
        else:
            self._blink(gs, target, getattr(gs, '_match_opp', None))

    def _blink(self, gs, cr, opponent):
        """Value blink: the creature really leaves (permanent-left notice;
        a token ceases to exist) and re-enters summoning sick, then one ETB."""
        leave_battlefield(gs, cr, "exile")
        if not any(c is cr for c in gs.zones.exile):
            return   # a token: it does not come back
        gs.zones.exile.remove(cr)
        gs.zones.battlefield.append(cr)
        cr.turn_entered = gs.turn; cr.summoning_sickness = True
        if cr.name in (ATRAXA, SOLITUDE):
            # registered handlers: Atraxa picks one card per type, Solitude
            # removes via leave_battlefield (permanent-left notice, tokens cease)
            from engine.card_effects import on_etb
            on_etb(gs, cr)
        else:
            self._etb(gs, cr, opponent)   # Riddler: draw 1 with its own static

    def _atraxa_etb(self, gs, target):
        if target.name == ATRAXA:   # top 10, one of each type: ~draw 4
            self._draw(gs, 4)
            gs._log(f"    Atraxa ETB: draw ~4 from top 10")

    def _resolve_mending(self, gs, card):
        """Oracle: 'You gain 2 life, draw two cards, then discard two cards.'
        Discard order: a reanimation target, surplus lands (one stays for the
        next land drop), spare spells, then the last land; Goryo's and
        Ephemerate go only when nothing else is left."""
        gs.life += 2
        self._draw(gs, 2)
        keep = (GORYOS, EPHEMERATE)
        for _ in range(2):
            hand = gs.zones.hand
            lands = [c for c in hand if c.is_land()]
            pool = ([c for c in hand if c.name in REANIMATE_TARGETS]
                    or lands[1:]
                    or [c for c in hand if not c.is_land() and c.name not in keep]
                    or lands
                    or hand)
            if not pool:
                break
            hand.remove(pool[0]); gs.zones.graveyard.append(pool[0])
            gs._log(f"  Faithful Mending: discard {pool[0].name}")

    def _draw(self, gs, n):
        """Draw with Quantum Riddler static.
        Oracle: 'As long as you have one or fewer cards in hand, if you would draw
        one or more cards, you draw that many cards plus one instead.'
        """
        quantum_on_board = any(c.name == QUANTUM for c in gs.zones.battlefield)
        if quantum_on_board and len(gs.zones.hand) <= 1:
            n += 1
        gs.zones.draw(n)

    def _blink_best_etb(self, gs, opponent):
        for name in (SOLITUDE, ATRAXA, QUANTUM):
            cr = next((c for c in gs.zones.battlefield if c.name == name), None)
            if cr:
                self._etb(gs, cr, opponent)
                return

    def _etb(self, gs, cr, opponent):
        """Re-fire a blinked creature's ETB (Solitude, Atraxa, Riddler)."""
        name = cr.name
        if name == SOLITUDE and opponent:
            opp_cr = [x for x in opponent.zones.battlefield
                     if x.has(Tag.CREATURE) and not x.is_land()]
            if opp_cr:
                t = max(opp_cr, key=lambda x: safe_power(x))
                opponent.zones.battlefield.remove(t)
                opponent.zones.exile.append(t)
                opponent.life += safe_power(t)  # oracle: controller gains life = power
                gs._log(f"  Blink Solitude: exile {t.name} (+{safe_power(t)} life to opp)")
        elif name == ATRAXA:
            gs.zones.draw(4)
            gs._log(f"  Blink Atraxa: draw ~4")
        elif name == QUANTUM:
            self._draw(gs, 1)
            gs._log(f"  Blink Quantum: draw 1")

    def declare_attackers(self, gs, opponent):
        return [c for c in gs.zones.battlefield
                if not c.is_land() and c.has(Tag.CREATURE)
                and not getattr(c, 'summoning_sickness', False)
                and not getattr(c, 'tapped', False)]

    def declare_blockers(self, gs, opp, attackers):
        return {}

    def respond_to_spell(self, gs, opponent, spell): return None
    def end_step_actions(self, gs, opponent): pass

    def own_end_step(self, gs, opponent):
        """Goryo's Vengeance: exile each creature a Goryo's reanimated this turn
        (and that was not blinked) at our end step."""
        targets, self._goryo_exiles = self._live_exiles(gs), []
        for target in targets:
            gs.zones.battlefield[:] = [c for c in gs.zones.battlefield if c is not target]
            gs.zones.exile.append(target)
            gs._log(f"  Goryo's Vengeance: exile {target.name} at end step")

    def _play_land_if_able(self, gs):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played: return
        def score(c):
            n = (c.name or '').lower()
            if 'delta' in n or 'strand' in n or 'flats' in n: return 0
            if 'grave' in n or 'shrine' in n or 'fountain' in n: return 1
            return 3
        gs.play_land(min(lands, key=score))
