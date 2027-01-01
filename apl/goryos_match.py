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
from engine.match_state import safe_power, safe_toughness, has_ward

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
FAITHFUL  = "Faithful Mending"
GAZE      = "Otherworldly Gaze"
SPELLBOMB = "Nihil Spellbomb"
PEST      = "Pest Control"
MARCH     = "March of Otherworldly Light"

REANIMATE_TARGETS = {ATRAXA, GRISELBRAND, ULAMOG_D}
REMOVAL = {SOLITUDE, PRISMATIC, FATAL}


def _is_threat(c):
    """Worth a removal spell: two power, or any creature card (not a 0-cost token)."""
    return safe_power(c) >= 2 or getattr(c, 'cmc', 0) >= 1


class GoryosMatchAPL(MatchAPL):
    name = "Goryos Vengeance"
    win_condition_damage = 20
    max_turns = 12

    def __init__(self):
        self._combo_assembled = False
        self._ephemerate_rebound = False
        self._goryo_exile = None   # creature Goryo's Vengeance must exile at our end step

    def keep(self, hand, mulligans, on_play):
        """Snap keep: Goryo's + Atraxa/Griselbrand + Ephemerate. Or Psychic Frog + discard fuel."""
        if len(hand) <= 4: return True
        lands = sum(1 for c in hand if c.is_land())
        has_goryos = any(c.name == GORYOS for c in hand)
        has_target = any(c.name in REANIMATE_TARGETS for c in hand)
        has_eph = any(c.name == EPHEMERATE for c in hand)
        has_frog = any(c.name == PSYCHIC for c in hand)
        has_mending = any(c.name == FAITHFUL for c in hand)
        has_solitude = any(c.name == SOLITUDE for c in hand)
        threats = sum(1 for c in hand if c.name in (PSYCHIC, QUANTUM, SOLITUDE))

        if lands == 0: return False
        if has_goryos and has_target and lands >= 2: return True  # combo hand
        if has_goryos and has_target and has_eph: return True  # full combo
        if has_frog and has_target and lands >= 2: return True  # discard Atraxa, play Frog
        if has_mending and has_target and lands >= 2: return True  # Mending bins the target
        if has_goryos and (has_mending or has_frog) and lands >= 2: return True  # enabler + spell, dig for a target
        if threats >= 2 and lands >= 2: return True  # fair game
        if 2 <= lands <= 4 and (has_frog or has_mending or threats >= 1): return True  # a normal hand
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
        if self._ephemerate_rebound:
            self._ephemerate_rebound = False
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
                          if not c.is_land() and c.has(Tag.CREATURE) and _is_threat(c)
                          and not has_ward(c)]
            if opp_threats:
                for c in list(gs.zones.hand):
                    if c.name == SOLITUDE:
                        white_cards = [x for x in gs.zones.hand if x != c and not x.is_land()
                                      and 'W' in (getattr(x, 'colors', []) or [])]
                        if white_cards:
                            # Keep Ephemerate to save the Solitude (it was pitched first).
                            pitch = next((x for x in white_cards if x.name != EPHEMERATE),
                                         white_cards[0])
                            gs.zones.hand.remove(pitch); gs.zones.exile.append(pitch)
                            gs.zones.hand.remove(c)
                            target = max(opp_threats, key=lambda c: (getattr(c, 'cmc', 0) >= 1, safe_power(c), getattr(c, 'cmc', 0)))   # a card before a token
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
                                self._ephemerate_rebound = True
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

        # 2b. Faithful Mending / Psychic Frog: put a reanimation target in the graveyard
        self._faithful_mending(gs)
        self._frog_discard(gs)
        self._otherworldly_gaze(gs)
        self._nihil_spellbomb(gs)

        # 3. THE COMBO: Goryo's Vengeance ({1}{B}) — reanimate from GY
        gy_targets = [c for c in gs.zones.graveyard if c.name in REANIMATE_TARGETS]
        if gy_targets and gs.mana_pool.can_pay("{1}{B}", 2):   # needs black, not any two lands
            for c in list(gs.zones.hand):
                if c.name == GORYOS:
                    # Pay for Ephemerate together with Goryo's when we can, so the
                    # generic mana does not eat the white source.
                    eph = next((x for x in gs.zones.hand if x.name == EPHEMERATE), None)
                    if eph and gs.mana_pool.can_pay("{1}{B}{W}", 3):
                        gs.mana_pool.pay("{1}{B}{W}", 3)
                    else:
                        eph = None
                        gs.mana_pool.pay("{1}{B}", 2)
                    gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                    # Reanimate best target
                    target = max(gy_targets, key=lambda x: getattr(x, 'cmc', 0))
                    gs.zones.graveyard.remove(target)
                    gs.zones.battlefield.append(target)
                    target.turn_entered = gs.turn; target.summoning_sickness = False  # haste!
                    gs._log(f"  GORYO'S VENGEANCE: reanimate {target.name} (haste!)")
                    self._combo_assembled = True
                    self._goryo_exile = target   # "Exile it at the beginning of the next end step."
                    # Atraxa ETB: look at top 10, take one of each type (simulate as draw 4)
                    if target.name == ATRAXA:
                        self._draw(gs, 4)
                        gs._log(f"    Atraxa ETB: draw ~4 from top 10")
                    elif target.name == GRISELBRAND:
                        # Pay 7 life: draw 7
                        if gs.life > 7:
                            gs.life -= 7; self._draw(gs, 7)
                            gs._log(f"    Griselbrand: pay 7 life, draw 7")
                    # EPHEMERATE to keep permanently!
                    # ponytail: the real line is attack with haste, then Ephemerate in
                    # response to the end-step exile trigger. Casting it here and
                    # leaving the creature able to attack reaches the same board;
                    # there is no engine blink path, so the ETB is re-fired by hand.
                    if eph:   # paid for above; it used to be cast for free
                        gs.zones.hand.remove(eph); gs.zones.exile.append(eph)
                        self._ephemerate_rebound = True
                        self._goryo_exile = None   # blinked: it re-entered as a new object
                        gs._log(f"    Ephemerate: {target.name} STAYS permanently (rebound next turn)")
                        # Re-trigger ETB on re-entry
                        if target.name == ATRAXA:
                            self._draw(gs, 4)
                            gs._log(f"    Atraxa ETB #2: draw ~4 more")
                    avail = gs.mana_pool.total()
                    break
        else:
            # No targets in GY — try to discard one via Psychic Frog
            pass

        self._cheap_removal(gs, opponent)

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
            if c.name == QUANTUM and gs.cast_spell_warp(c):   # Warp {1}{U}
                gs._log(f"  Quantum Riddler: warp")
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

    def _cheap_removal(self, gs, opponent):
        """Prismatic Ending and March of Otherworldly Light on the best creature they can
        hit; Pest Control when it destroys two or more and none of ours."""
        # ponytail: paid and resolved by hand like Fatal Push, so they cannot be countered;
        # converge is taken as one colour per mana spent (three-colour fetch mana base).
        if opponent is None:
            return
        for c in list(gs.zones.hand):
            total = gs.mana_pool.total()
            if c.name == PEST and gs.mana_pool.can_pay("{W}{B}", 2):
                small = [x for x in opponent.zones.battlefield
                         if not x.is_land() and getattr(x, 'cmc', 0) <= 1]
                ours = [x for x in gs.zones.battlefield
                        if not x.is_land() and getattr(x, 'cmc', 0) <= 1]
                if len(small) < 2 or ours:
                    continue
                gs.mana_pool.pay("{W}{B}", 2)
                for x in small:
                    opponent.zones.battlefield.remove(x)
                    opponent.zones.graveyard.append(x)
                gs._log(f"  Pest Control: destroy {len(small)}")
            elif c.name in (PRISMATIC, MARCH):
                extra = 0 if c.name == PRISMATIC else 1      # March costs {X}{W}
                def cost(x):
                    return max(1, getattr(x, 'cmc', 0)) + extra if c.name == PRISMATIC \
                        else getattr(x, 'cmc', 0) + 1
                hit = [x for x in opponent.zones.battlefield
                       if x.has(Tag.CREATURE) and not x.is_land() and _is_threat(x)
                       and not has_ward(x)
                       and cost(x) <= total
                       and gs.mana_pool.can_pay("{W}" if cost(x) == 1 else "{%d}{W}" % (cost(x) - 1), cost(x))]
                if not hit:
                    continue
                t = max(hit, key=lambda c: (getattr(c, 'cmc', 0) >= 1, safe_power(c), getattr(c, 'cmc', 0)))
                n = cost(t)
                gs.mana_pool.pay("{W}" if n == 1 else "{%d}{W}" % (n - 1), n)
                opponent.zones.battlefield.remove(t)
                opponent.zones.exile.append(t)
                gs._log(f"  {c.name}: exile {t.name}")
            else:
                continue
            gs.zones.hand.remove(c)
            gs.zones.graveyard.append(c)
            gs.noncreature_spells_this_turn += 1

    def _faithful_mending(self, gs):
        """Faithful Mending ({W}{U}): gain 2, draw two, discard two. Flashback {1}{W}{U}.

        From hand it goes through cast_spell (so it can be countered) with the engine handler
        switched off: the handler discards lands first, and this deck must discard its
        reanimation targets first.
        """
        for c in list(gs.zones.hand):
            if c.name == FAITHFUL and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                keep = gs.resolved_by_pilot
                gs.resolved_by_pilot = frozenset(keep) | {FAITHFUL}
                try:
                    cast = gs.cast_spell(c)
                finally:
                    gs.resolved_by_pilot = keep
                if cast and not getattr(gs, "last_cast_countered", False):
                    self._resolve_mending(gs)
                return
        # ponytail: the flashback is paid and resolved by hand (no flashback path through the
        # stack here), so it cannot be countered. Route it through the stack when one exists.
        for c in list(gs.zones.graveyard):
            if c.name == FAITHFUL and gs.mana_pool.can_pay("{1}{W}{U}", 3):
                gs.mana_pool.pay("{1}{W}{U}", 3)
                gs.zones.graveyard.remove(c)
                gs.zones.exile.append(c)
                gs.noncreature_spells_this_turn += 1
                self._resolve_mending(gs)
                return

    def _otherworldly_gaze(self, gs):
        """Otherworldly Gaze ({U}, flashback {1}{U}): surveil 3. Reanimation targets go to
        the graveyard, so do lands once four are in play; the rest stay on top."""
        def surveil():
            top = gs.zones.library[:3]
            lands = sum(1 for c in gs.zones.battlefield if c.is_land())
            for c in top:
                if c.name in REANIMATE_TARGETS or (c.is_land() and lands >= 4):
                    gs.zones.library.remove(c)
                    gs.zones.graveyard.append(c)
                    gs._log(f"  Otherworldly Gaze: {c.name} to the graveyard")

        if any(c.name in REANIMATE_TARGETS for c in gs.zones.graveyard):
            return                                    # the graveyard is stocked
        for c in list(gs.zones.hand):
            if c.name == GAZE and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                keep = gs.resolved_by_pilot
                gs.resolved_by_pilot = frozenset(keep) | {GAZE}
                try:
                    cast = gs.cast_spell(c)
                finally:
                    gs.resolved_by_pilot = keep
                if cast and not getattr(gs, "last_cast_countered", False):
                    surveil()
                return
        for c in list(gs.zones.graveyard):            # ponytail: flashback paid by hand, as Mending's
            if c.name == GAZE and gs.mana_pool.can_pay("{1}{U}", 2):
                gs.mana_pool.pay("{1}{U}", 2)
                gs.zones.graveyard.remove(c)
                gs.zones.exile.append(c)
                gs.noncreature_spells_this_turn += 1
                surveil()
                return

    def _nihil_spellbomb(self, gs):
        """Nihil Spellbomb ({1}): cast it, and once there is {B} to spare, sacrifice it for
        a card. ponytail: the opponent's graveyard is exiled only when it holds a creature."""
        for c in list(gs.zones.hand):
            if c.name == SPELLBOMB and gs.mana_pool.can_cast(c.mana_cost, c.cmc) and gs.mana_pool.total() >= 3:
                gs.cast_spell(c)
                break
        for c in list(gs.zones.battlefield):
            if c.name == SPELLBOMB and c.turn_entered != gs.turn and gs.mana_pool.can_pay("{B}", 1) \
                    and gs.mana_pool.total() >= 3:
                gs.mana_pool.pay("{B}", 1)
                gs.zones.battlefield.remove(c)
                gs.zones.graveyard.append(c)
                opp = getattr(gs, "_match_opp", None)
                if opp is not None and any(x.has(Tag.CREATURE) for x in opp.zones.graveyard):
                    opp.zones.exile.extend(opp.zones.graveyard)
                    del opp.zones.graveyard[:]
                self._draw(gs, 1)
                gs._log("  Nihil Spellbomb: sacrificed, draw a card")
                break

    def _resolve_mending(self, gs):
        gs.life += 2
        self._draw(gs, 2)
        for _ in range(2):
            victim = self._discard_choice(gs)
            if victim is None:
                break
            gs.zones.hand.remove(victim)
            gs.zones.graveyard.append(victim)
            gs._log(f"  Faithful Mending: discard {victim.name}")

    def _discard_choice(self, gs):
        """What to discard: a reanimation target, then a land beyond the fourth, then the
        most expensive card that is not part of the combo."""
        hand = gs.zones.hand
        if not hand:
            return None
        targets = [c for c in hand if c.name in REANIMATE_TARGETS]
        if targets:
            return max(targets, key=lambda c: getattr(c, "cmc", 0))
        lands_in_play = sum(1 for c in gs.zones.battlefield if c.is_land())
        lands = [c for c in hand if c.is_land()]
        if lands and lands_in_play + len(lands) > 4:
            return lands[-1]
        spare = [c for c in hand if not c.is_land() and c.name not in (GORYOS, EPHEMERATE)]
        pool = spare or list(hand)
        return max(pool, key=lambda c: getattr(c, "cmc", 0))

    def _frog_discard(self, gs):
        """Psychic Frog: 'Discard a card: put a +1/+1 counter on this creature.' Used to bin
        a reanimation target; it was only done at the moment the Frog was cast."""
        frog = next((c for c in gs.zones.battlefield if c.name == PSYCHIC), None)
        if frog is None:
            return
        for t in [c for c in gs.zones.hand if c.name in REANIMATE_TARGETS]:
            gs.zones.hand.remove(t)
            gs.zones.graveyard.append(t)
            frog.counters += 1
            gs._log(f"  Psychic Frog: discard {t.name} (+1/+1 counter)")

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
                return

    def declare_attackers(self, gs, opponent):
        ready = [c for c in gs.zones.battlefield
                 if not c.is_land() and c.has(Tag.CREATURE)
                 and not getattr(c, 'summoning_sickness', False)
                 and not getattr(c, 'tapped', False)]
        # A creature Goryo's Vengeance brought back is exiled at end of turn: it attacks.
        hasty = self._goryo_exile.name if self._goryo_exile is not None else None
        attackers = self.safe_attackers(gs, opponent, ready, always=(hasty,) if hasty else ())
        self._frog_feeds_on_spares(gs, attackers)
        return attackers

    def _frog_feeds_on_spares(self, gs, attackers):
        """An attacking Psychic Frog eats the cards the hand cannot use: second and later
        copies of Ephemerate and Goryo's Vengeance, and lands past the sixth. It attacked
        for two a turn with four Ephemerates in hand."""
        frog = next((a for a in attackers if a.name == PSYCHIC), None)
        if frog is None:
            return
        spare, seen = [], set()
        for c in gs.zones.hand:
            if c.name in (EPHEMERATE, GORYOS):
                if c.name in seen:
                    spare.append(c)
                seen.add(c.name)
        in_play = sum(1 for c in gs.zones.battlefield if c.is_land())
        spare += [c for c in gs.zones.hand if c.is_land()][max(0, 6 - in_play):]
        for c in spare:
            gs.zones.hand.remove(c)
            gs.zones.graveyard.append(c)
            frog.counters += 1
            gs._log(f"  Psychic Frog: discard {c.name} (+1/+1 counter)")

    def declare_blockers(self, gs, opp, attackers):
        """The default blocks, after Psychic Frog has grown: 'Discard a card: put a +1/+1
        counter on this creature' works at instant speed, so an untapped Frog discards
        its reanimation targets and spare lands before blocks. A 1/2 Frog used to watch
        a 3/4 go by with Atraxa stuck in hand."""
        frog = next((c for c in gs.zones.battlefield
                     if c.name == PSYCHIC and not getattr(c, 'tapped', False)), None)
        if frog is not None and attackers:
            in_play = sum(1 for c in gs.zones.battlefield if c.is_land())
            lands = [c for c in gs.zones.hand if c.is_land()]
            spare = [c for c in gs.zones.hand if c.name in REANIMATE_TARGETS]
            spare += lands[max(0, 5 - in_play):]          # keep enough to reach five lands
            for c in spare[:3]:
                gs.zones.hand.remove(c)
                gs.zones.graveyard.append(c)
                frog.counters += 1
                gs._log(f"  Psychic Frog: discard {c.name} before blocks (+1/+1 counter)")
        return MatchAPL.declare_blockers(self, gs, opp, attackers)

    def respond_to_spell(self, gs, opponent, spell):
        """Default responses, minus the combo pieces: the default reads Ephemerate's
        'exile target creature' as removal and threw it away on the opponent's turn."""
        # ponytail: if Ephemerate is the first instant in hand, a March behind it is not
        # considered this window. Filter the hand instead if that starts to matter.
        c = super().respond_to_spell(gs, opponent, spell)
        return None if c is not None and c.name in (EPHEMERATE, GORYOS) else c

    def main_phase2(self, gs):
        """Nothing: the main phase casts what this deck wants on its own turn. The
        inherited default emptied the hand after combat (removal and blink spells with
        no target)."""

    def end_step_actions(self, gs, opponent): pass

    def own_end_step(self, gs, opponent):
        """Goryo's Vengeance: exile the reanimated creature at our end step."""
        target, self._goryo_exile = self._goryo_exile, None
        if target is not None and any(c is target for c in gs.zones.battlefield):
            gs.zones.battlefield[:] = [c for c in gs.zones.battlefield if c is not target]
            gs.zones.exile.append(target)
            gs._log(f"  Goryo's Vengeance: exile {target.name} at end step")

    def choose_discards(self, gs, n):
        """Cleanup discard: a reanimation target first (see _discard_choice)."""
        out, hand = [], list(gs.zones.hand)
        for _ in range(n):
            gs.zones.hand[:] = [c for c in hand if c not in out]
            pick = self._discard_choice(gs)
            if pick is None:
                break
            out.append(pick)
        gs.zones.hand[:] = hand
        return out

    def _hold_land_to_discard(self, gs):
        """Eight cards, Goryo's Vengeance and a target in hand, nothing in the graveyard
        to bring back and no Frog or Mending to put one there: keep the land, discard the
        target at cleanup, reanimate next turn. The pilot played every land and sat on
        two Atraxas, a Griselbrand and a Vengeance for thirteen turns."""
        hand = gs.zones.hand
        if len(hand) != 8 or not any(c.name == GORYOS for c in hand):
            return False
        if not any(c.name in REANIMATE_TARGETS for c in hand):
            return False
        if any(c.name in REANIMATE_TARGETS for c in gs.zones.graveyard):
            return False
        if any(c.name == PSYCHIC for c in gs.zones.battlefield):
            return False
        if any(c.name in (FAITHFUL, PSYCHIC) for c in hand):
            return False
        return sum(1 for c in gs.zones.battlefield if c.is_land()) >= 2

    def _play_land_if_able(self, gs):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played: return
        if self._hold_land_to_discard(gs):
            gs._log("  Holding the land: eight cards, a target goes to the graveyard at cleanup")
            return
        def score(c):
            n = (c.name or '').lower()
            if 'delta' in n or 'strand' in n or 'flats' in n: return 0
            if 'grave' in n or 'shrine' in n or 'fountain' in n: return 1
            return 3
        gs.play_land(min(lands, key=score))
