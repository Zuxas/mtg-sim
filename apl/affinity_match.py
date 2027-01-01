"""
apl/affinity_match.py — Oracle-audited Izzet Affinity APL (Modern)

Playbook engines:
A. Pinnacle Emissary Token Flood — creates artifact creature tokens
B. Weapons Manufacturing + Engineered Explosives — sac artifacts for burst damage
C. Urza's Saga + Emry Recursion — Saga constructs + Emry recasts from GY

Key cards: Kappa Cannoneer (ward, grows on artifact ETB), Mox Opal (free mana),
Pinnacle Emissary (token flood), Arcbound Ravager (sac for +1/+1 counters),
Metallic Rebuke (affinity counter), Urza's Saga (constructs + tutor)
"""
import os
from typing import Optional
from data.card import Card, Tag
from engine.game_state import GameState
from apl.match_apl import MatchAPL
from apl.aware_match_apl import AwareMatchAPL
from engine.match_state import safe_power, safe_toughness

KAPPA      = "Kappa Cannoneer"
PINNACLE   = "Pinnacle Emissary"
WEAPONS    = "Weapons Manufacturing"
EE         = "Engineered Explosives"
MOX_OPAL   = "Mox Opal"
BAUBLE     = "Mishra's Bauble"
EMRY       = "Emry, Lurker of the Loch"
RAVAGER    = "Arcbound Ravager"
REBUKE     = "Metallic Rebuke"
SAGA       = "Urza's Saga"
SHADOWSPEAR= "Shadowspear"
SKATEBOARD = "Skateboard"
SALVAGE    = "Salvage Titan"
# Artifacts that have done their job once they are on the battlefield: what Salvage Titan eats.
FODDER = ("Tormod's Crypt", "Welding Jar", "Mishra's Bauble", "Claws of Gix", "Pithing Needle")

ARTIFACTS = {MOX_OPAL, BAUBLE, EE, SHADOWSPEAR, SKATEBOARD, WEAPONS,
             "Tormod's Crypt", "Claws of Gix", "Welding Jar", "Aether Spellbomb", "Pithing Needle"}


class IzzetAffinityMatchAPL(AwareMatchAPL):
    name = "Izzet Affinity"
    win_condition_damage = 20
    max_turns = 10

    # R4 opt-in: Pinnacle Emissary has Warp {U/R}. Setting this activates the
    # match_runner end-step warp tick + cast-from-exile aliasing (gate fires if
    # either seat opts in; non-warp matchups stay byte-identical). The cast loop
    # warp-casts Pinnacle cheaply for an early Drone-engine turn, the tick exiles
    # it, and the recast block below replays it for full value on a later turn.
    WANTS_WARP = True

    # R1 opt-in (Stage B 2026-06-27): now extends AwareMatchAPL, so the inherited
    # priority_action / _r1_choose_counter route the 3 Metallic Rebukes through the
    # shipped stack-priority machinery (+ COUNTER_VALIDITY["Metallic Rebuke"]). Flips
    # the fidelity gate counterspell_on_stack low -> high (PROMOTABLE). MRO note: this
    # class's own keep/bottom/main_phase*/declare_attackers/declare_blockers shadow
    # AwareMatchAPL's, so combat + mulligan are UNCHANGED by the re-base.
    WANTS_PRIORITY_STACK = True
    COUNTER_CARDS = {REBUKE}
    COUNTER_COST = int(os.environ.get("AFFINITY_COUNTER_COST", "2"))  # Phase-2 sweep winner (n=300:
                      # 0->42.0 1->42.0 2->42.3 3->41.9; all within noise, no regression vs 41% baseline).
                      # full Rebuke cost is {2}{U}=3 but reserve fires only conditionally (reserve_mana).

    def __init__(self):
        self._artifact_count = 0
        self._kappa_counters = 0
        self._opal_used = False
        self._saga_lore = {}                 # id(Urza's Saga) -> lore counters
        self._artifacts_cast_this_turn = 0   # for Pinnacle Emissary Drone creation
        self._munitions_pending = 0          # Weapons Manufacturing Munitions tokens

    def _count_artifacts(self, gs):
        """Count artifacts on battlefield for affinity/metalcraft."""
        return sum(1 for c in gs.zones.battlefield
                  if not c.is_land() and 'artifact' in (getattr(c, 'type_line', '') or '').lower())

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4: return True
        lands = sum(1 for c in hand if c.is_land())
        artifacts = sum(1 for c in hand if c.name in ARTIFACTS or c.name == MOX_OPAL)
        threats = sum(1 for c in hand if c.name in (KAPPA, PINNACLE, EMRY, RAVAGER))
        has_opal = any(c.name == MOX_OPAL for c in hand)
        
        if lands == 0 and not has_opal: return False
        if artifacts >= 2 and threats >= 1: return True
        if has_opal and threats >= 1 and lands >= 1: return True
        if threats >= 2 and lands >= 1: return True
        if 2 <= lands <= 4 and (threats >= 1 or artifacts >= 2): return True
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
        self._artifact_count = self._count_artifacts(gs)
        self._artifacts_cast_this_turn = 0
        self._opal_used = False
        from engine.keywords import KWTag as _KW
        for k in gs.zones.battlefield:              # last turn's "can't be blocked" has ended
            if getattr(k, "_kappa_evasive", False):
                k.tags.discard(_KW.FLYING)
                k._kappa_evasive = False
        avail = gs.mana_pool.total()

        # R4: recast a warp-exiled Pinnacle from exile for FULL value on a LATER
        # turn (permanent Drone engine). WANTS_WARP gates this; match_runner aliases
        # gs.zones.exile to this player's persistent exile list. cast_spell_from_warp_exile
        # pays the full {1}{U}{R} through cast_spell and clears the markers so it can't loop.
        if getattr(self, "WANTS_WARP", False):
            for c in list(getattr(gs.zones, "exile", [])):
                if (getattr(c, "_warp_recastable", False)
                        and gs.turn > getattr(c, "_warp_exiled_turn", gs.turn)
                        and gs.mana_pool.can_cast(c.mana_cost, c.cmc)):
                    if gs.cast_spell_from_warp_exile(c):
                        gs._log(f"  R4 recast {c.name} from warp exile (full value)")
            avail = gs.mana_pool.total()

        # Karn, the Great Creator: "Activated abilities of artifacts your opponents control
        # can't be activated." Mana abilities too: no Mox Opal mana, no Ravager sacrifice.
        # The pilot ignored it.
        karn_lock = opponent is not None and any(
            c.name == "Karn, the Great Creator" for c in opponent.zones.battlefield)
        pinnacle_on_board = any(c.name == PINNACLE for c in gs.zones.battlefield)
        weapons_on_board = any(c.name == WEAPONS for c in gs.zones.battlefield)

        def _on_artifact_enter(is_nontoken=True):
            """Fire ETB triggers when an artifact enters the battlefield."""
            self._artifact_count += 1
            for k in gs.zones.battlefield:
                if k.name == KAPPA:
                    k.counters = (k.counters or 0) + 1
                    self._make_evasive(k)
            if weapons_on_board and is_nontoken:
                self._munitions_pending += 1  # Munitions token created

        def _on_artifact_cast():
            """Fire cast triggers when an artifact spell is cast."""
            self._artifacts_cast_this_turn += 1

        # 0. Mox Opal — free mana if metalcraft (3+ artifacts)
        for c in list(gs.zones.hand):
            if c.name == MOX_OPAL:
                gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                c.turn_entered = gs.turn
                _on_artifact_enter(is_nontoken=True)
                _on_artifact_cast()
                gs._log(f"  Mox Opal (artifacts: {self._artifact_count}, metalcraft: {self._artifact_count >= 3})")
                break

        # 1. Deploy cheap artifacts (free, ETB triggers Kappa + Weapons Manufacturing)
        for c in list(gs.zones.hand):
            if c.name in ARTIFACTS and getattr(c, 'cmc', 0) == 0:
                gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                c.turn_entered = gs.turn
                _on_artifact_enter(is_nontoken=True)
                _on_artifact_cast()
                gs._log(f"  Deploy {c.name} (artifact #{self._artifact_count})")

        # 1b. One-mana artifacts (Pithing Needle, Shadowspear, Skateboard): they were never
        # cast, because only zero-cost artifacts were deployed.
        for c in list(gs.zones.hand):
            if c.name in ARTIFACTS and getattr(c, 'cmc', 0) == 1 and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)
                if c in gs.zones.battlefield:
                    _on_artifact_enter(is_nontoken=True)
                    _on_artifact_cast()

        # 1c. Mox Opal's mana, once the cheap artifacts are down.
        if (self._count_artifacts(gs) >= 3 and not self._opal_used and not karn_lock
                and any(c.name == MOX_OPAL for c in gs.zones.battlefield)):
            gs.mana_pool.flex += 1
            self._opal_used = True
        avail = gs.mana_pool.total()

        # 1c'. Salvage Titan: "You may sacrifice three artifacts rather than pay this
        # spell's mana cost." A 6/4 for three spent trinkets; it was never cast.
        for c in list(gs.zones.hand):
            if c.name != SALVAGE:
                continue
            fodder = sorted((x for x in gs.zones.battlefield if x.name in FODDER),
                            key=lambda x: FODDER.index(x.name))[:3]
            if len(fodder) < 3:
                break
            for x in fodder:
                gs.zones.battlefield.remove(x)
                gs.zones.graveyard.append(x)
            gs.zones.hand.remove(c)
            gs.zones.battlefield.append(c)
            c.turn_entered = gs.turn
            c.summoning_sickness = True
            _on_artifact_enter(is_nontoken=True)
            _on_artifact_cast()
            gs._log("  Salvage Titan: sacrifice %s" % ", ".join(x.name for x in fodder))

        # 1d. Urza's Saga: Constructs on II and III, then fetch an artifact that costs 0 or 1.
        self._urzas_saga(gs, _on_artifact_enter)
        avail = gs.mana_pool.total()

        # 2. Weapons Manufacturing ({2}) — creates Munitions tokens on each artifact entering
        # Oracle: "Whenever a nontoken artifact you control enters, create a Munitions token
        # (an artifact token with 'When this token leaves the battlefield, it deals 2 damage')."
        for c in list(gs.zones.hand):
            if c.name == WEAPONS and avail >= 2:
                gs.cast_spell(c); _on_artifact_enter(); _on_artifact_cast()
                avail = gs.mana_pool.total()
                gs._log(f"  Weapons Manufacturing: each artifact entering now creates Munitions (+2 dmg on sac)")
                break

        # 3. Emry ({2}{U} with affinity for artifacts) — cast artifacts from GY
        # Oracle (ETB): "When Emry enters, mill four cards." — puts 4 cards from library to GY
        for c in list(gs.zones.hand):
            if c.name == EMRY:
                if gs.can_cast(c):          # the engine applies the discount
                    gs.cast_spell(c)
                    _on_artifact_enter()
                    # The engine handler mills the four cards; doing it again
                    # here milled eight.
                    gs._log(f"  Emry ETB: affinity, mill 4 -> GY ({len(gs.zones.graveyard)} in GY)")
                avail = gs.mana_pool.total()
                break

        # 4. Kappa Cannoneer ({5}{U}, ward {4}) — grows on artifact ETB, improvise
        # Improvise is approximated by the engine as {1} less per artifact;
        # the artifacts are not tapped for it (known gap).
        for c in list(gs.zones.hand):
            if c.name == KAPPA:
                if gs.can_cast(c):          # the engine applies the discount
                    gs.cast_spell(c)        # the handler puts on its own enters counter
                    if c in gs.zones.battlefield:
                        self._artifact_count += 1
                        self._make_evasive(c)
                        for k in gs.zones.battlefield:
                            if k.name == KAPPA and k is not c:
                                k.counters = (k.counters or 0) + 1
                                self._make_evasive(k)
                    gs._log(f"  Kappa: {safe_power(c)}/{safe_toughness(c)} (improvise, ward 4)")
                avail = gs.mana_pool.total()
                break

        # 5. Pinnacle Emissary ({3}{U}{R}) — creates 1/1 Drone flying tokens on each artifact cast.
        # Oracle: "Whenever you cast an artifact spell, create a 1/1 colorless Drone artifact
        # creature token with flying." Drone tokens ALSO trigger Kappa + Weapons Manufacturing.
        for c in list(gs.zones.hand):
            if c.name == PINNACLE:
                if gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    gs.cast_spell(c)
                    avail = gs.mana_pool.total()
                    break
                # R4 warp fallback: can't afford full {1}{U}{R} but can afford {U/R}.
                # Deploy Pinnacle for one turn of the Drone engine; the end-step tick
                # exiles it; the recast block above replays it full-value next turn.
                if getattr(self, "WANTS_WARP", False) and gs.mana_pool.can_cast("{U/R}", 1):
                    if gs.cast_spell_warp(c):
                        gs._log(f"  R4 warp-cast Pinnacle Emissary ({{U/R}}, exiles next end step)")
                        avail = gs.mana_pool.total()
                        break
        # Create Drones for all artifact casts so far this turn (if Pinnacle now on board
        # or was already on board). Post-cast is conservative; ideally fires per-cast.
        pinnacle_on_board = any(c.name == PINNACLE for c in gs.zones.battlefield)
        if pinnacle_on_board and self._artifacts_cast_this_turn > 0:
            for _ in range(self._artifacts_cast_this_turn):
                gs._make_token("Drone Token", "1", "1",
                               "Artifact Creature — Drone")
                _on_artifact_enter(is_nontoken=False)  # tokens don't trigger Weapons Mfg
            gs._log(f"  Pinnacle: {self._artifacts_cast_this_turn} Drone token(s) (flying, artifact)")

        # 6. Arcbound Ravager ({2}) — sacrifice artifacts for counters
        # Oracle: "Sacrifice an artifact: Put a +1/+1 counter on this creature.
        #          Modular 1 (enters with 1 +1/+1 counter)."
        for c in list(gs.zones.hand):
            if c.name == RAVAGER and avail >= 2:
                gs.cast_spell(c); _on_artifact_enter(); _on_artifact_cast()
                c.power = '1'; c.toughness = '1'
                # Modular 1: enters with 1 +1/+1 counter
                counters = 1
                # Activate sac ability: sacrifice expendable artifacts (tokens, Baubles, etc.)
                sac_fodder = [x for x in gs.zones.battlefield
                              if x.has(Tag.ARTIFACT) and x != c
                              and x.name not in (KAPPA, PINNACLE, EMRY, RAVAGER)
                              and not x.has(Tag.CREATURE)]
                if karn_lock:
                    sac_fodder = []
                for sac in sac_fodder[:4]:  # sac up to 4 artifacts
                    gs.zones.battlefield.remove(sac)
                    gs.zones.graveyard.append(sac)
                    counters += 1
                c.power = str(counters); c.toughness = str(counters)
                avail = gs.mana_pool.total()
                gs._log(f"  Ravager: {counters} counters (modular 1 + {counters-1} sac)")
                break

        # 6b. Weapons Manufacturing Munitions — convert pending Munitions to face damage.
        # Oracle: "When this token leaves the battlefield, it deals 2 damage to any target."
        # Sacrifice all Munitions tokens at end of main for damage (aggressive line).
        if self._munitions_pending > 0:
            names = {c.name for c in gs.zones.battlefield}
            if RAVAGER in names:                    # "Sacrifice an artifact": free
                n = self._munitions_pending
            elif "Claws of Gix" in names:           # "{1}, Sacrifice a permanent"
                n = min(self._munitions_pending, gs.mana_pool.total())
                if n:
                    gs.mana_pool.pay("{%d}" % n, n)
            else:
                n = 0                               # no outlet: the tokens wait
            if n:
                gs.damage_dealt += 2 * n
                self._munitions_pending -= n
                gs._log(f"  Weapons Mfg Munitions: sacrifice {n} token(s), {2 * n} damage")

        # 6c. Thoughtcast ({4}{U}, affinity for artifacts): draw two. It was never cast.
        for c in list(gs.zones.hand):
            if c.name == "Thoughtcast" and gs.can_cast(c):
                gs.cast_spell(c)
                break

        # 7. Removal with Metallic Rebuke (handled in respond_to_spell)

        # 8. Fill curve
        for c in list(gs.zones.hand):
            if c.has(Tag.CREATURE) and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)

    def _urzas_saga(self, gs, on_artifact_enter):
        """One lore counter a turn. II and III: {2}, {T}: create a 0/0 Construct that gets
        +1/+1 for each artifact you control (made in response to chapter III as well, which
        is the usual play). III: search for an artifact card with mana cost {0} or {1}, put
        it onto the battlefield; the Saga is then sacrificed."""
        artifacts = self._count_artifacts(gs)
        for c in gs.zones.battlefield:                      # Constructs follow the artifact count
            if getattr(c, "_saga_construct", False):
                c.power = c.toughness = str(artifacts)
        for saga in [c for c in gs.zones.battlefield if c.name == SAGA]:
            lore = self._saga_lore.get(id(saga), 0) + 1
            self._saga_lore[id(saga)] = lore
            if lore >= 2 and gs.mana_pool.total() >= 2:
                gs.mana_pool.pay("{2}", 2)
                tok = gs._make_token("Construct Token", "0", "0", "Token Artifact Creature - Construct")
                tok._saga_construct = True
                on_artifact_enter(is_nontoken=False)
                n = self._count_artifacts(gs)
                tok.power = tok.toughness = str(n)
                gs._log("  Urza's Saga: Construct %d/%d" % (n, n))
            if lore >= 3:
                cheap = [c for c in gs.zones.library
                         if "Artifact" in (c.type_line or "") and getattr(c, "cmc", 9) <= 1 and not c.is_land()]
                pick = next((c for c in cheap if c.name == SHADOWSPEAR), None) or (cheap[0] if cheap else None)
                if pick is not None:
                    gs.zones.library.remove(pick)
                    gs.zones.battlefield.append(pick)
                    pick.turn_entered = gs.turn
                    on_artifact_enter(is_nontoken=True)
                gs.zones.battlefield.remove(saga)
                gs.zones.graveyard.append(saga)
                gs._log("  Urza's Saga III: fetch %s" % (pick.name if pick else "nothing"))

    def _make_evasive(self, kappa):
        """Kappa Cannoneer can't be blocked this turn.
        ponytail: the combat code has no "can't be blocked", so flying stands in for it until
        our next main phase; a flier or a reach creature can still block. Add the keyword to
        combat if that shows up in a matchup."""
        from engine.keywords import KWTag
        if KWTag.FLYING not in kappa.tags:
            kappa.tags.add(KWTag.FLYING)
            kappa._kappa_evasive = True

    def declare_attackers(self, gs, opponent):
        ready = [c for c in gs.zones.battlefield
                 if not c.is_land() and c.has(Tag.CREATURE)
                 and not getattr(c, 'summoning_sickness', False)
                 and not getattr(c, 'tapped', False)]
        # It attacked with everything every turn and so never had an untapped blocker.
        # Kappa Cannoneer attacks regardless: it is unblockable the turn an artifact enters.
        return self.safe_attackers(gs, opponent, ready, always=(KAPPA,))

    def declare_blockers(self, gs, opp, attackers):
        """The MatchAPL default, minus Drone tokens blocking ground creatures (oracle:
        'This token can block only creatures with flying').

        The old version only blocked with creatures that were not summoning sick (a
        creature can block the turn it arrives) and put the biggest blocker in front of
        the biggest attacker whatever the trade."""
        from engine.keywords import KWTag
        from engine.match_runner import _can_block, _can_fight
        from engine.match_state import optimal_blocking
        mine = [c for c in gs.zones.battlefield
                if not c.is_land() and _can_block(c) and not getattr(c, 'tapped', False)]
        their_power = sum(safe_power(c) for c in opp.zones.battlefield
                          if not c.is_land() and _can_fight(c)
                          and not getattr(c, 'summoning_sickness', False))
        clock = max(1, -(-gs.life // their_power)) if their_power > 0 else 99
        drones = [c for c in mine if c.name == "Drone Token"]
        blocks = optimal_blocking([c for c in mine if c.name != "Drone Token"],
                                  attackers, gs.life, clock) or {}
        flyers = [x for x in attackers
                  if id(x) not in blocks and KWTag.FLYING in getattr(x, 'tags', ())]
        if drones and flyers:
            blocks.update(optimal_blocking(drones, flyers, gs.life, clock) or {})
        return blocks

    # ---- Stage B: keep the AwareMatchAPL re-base blast radius minimal ----------
    # The inherited combat-instant hooks would newly fire on defense (tapping our
    # lands for a scan that finds nothing castable -- affinity has no MATCH_REMOVAL).
    # No-op them so only the intended R1 counters + reserve_mana change behavior.
    def pre_combat_instant(self, gs, opponent):
        pass

    def post_attackers_instant(self, gs, opponent, attackers):
        pass

    def _affinity_is_beatdown(self, gs):
        """Local beatdown check. Do NOT reuse AwareMatchAPL._i_am_beatdown -- it reads
        match-dmg attrs this APL's overridden main path may not populate."""
        attackers = sum(1 for c in gs.zones.battlefield
                        if c.has(Tag.CREATURE) and not c.is_land()
                        and not getattr(c, "summoning_sickness", False))
        return attackers >= 2 or getattr(gs, "damage_dealt", 0) >= 10

    def reserve_mana(self, gs, opponent):
        """Hold up Metallic Rebuke ONLY when we have one AND aren't the beatdown, so the
        tempo tax doesn't tank the aggro clock. COUNTER_COST swept in Phase 2."""
        has_rebuke = any(c.name == REBUKE for c in gs.zones.hand)
        if has_rebuke and self.COUNTER_COST > 0 and not self._affinity_is_beatdown(gs):
            gs.mana_reserve = self.COUNTER_COST
        else:
            gs.mana_reserve = 0

    def respond_to_spell(self, gs, opponent, spell):
        """Metallic Rebuke — affinity counter ({2}{U} - artifacts)."""
        if not spell: return None
        rebuke_cost = max(1, 3 - self._count_artifacts(gs))
        for c in list(gs.zones.hand):
            if c.name == REBUKE and gs.mana_pool.total() >= rebuke_cost:
                gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                gs._log(f"  Metallic Rebuke: counter {spell.name} (cost {rebuke_cost})")
                return c
        return None

    def end_step_actions(self, gs, opponent): pass

    def _play_land_if_able(self, gs):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played: return
        def score(c):
            n = (c.name or '').lower()
            if 'saga' in n: return 0  # Urza's Saga is priority
            if 'islet' in n or 'canal' in n: return 1
            return 3
        gs.play_land(min(lands, key=score))
