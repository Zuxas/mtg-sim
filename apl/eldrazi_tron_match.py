"""
apl/eldrazi_tron_match.py — Oracle-audited Eldrazi Tron APL (Modern)

Playbook engines:
A. Tron Assembly — Expedition Map finds pieces → T3 seven mana
B. Karn Toolbox — Karn fetches silver bullets from SB (Ensnaring Bridge, Trinisphere, etc.)
C. Ugin Exile Cascade — Ugin cast/static: exile colored permanents, +2 draw, 0 add mana

Key cards:
- Tron lands: Tower+Mine+Plant = 7 mana (individually 1 each)
- Expedition Map {1}: sac → search for any land (find Tron piece)
- Karn, the Great Creator {4}: +1 exile artifact, -2 fetch from SB/exile
- Ugin, Eye of the Storms {7}: cast trigger exile, static exile on colorless cast
- Thought-Knot Seer {3}{C}: ETB exile card from opponent's hand, they draw on death
- Sowing Mycospawn {3}{G}: cast trigger → land to battlefield, kicker exile land
- Devourer of Destiny {5}{C}{C}: opening hand scry, cast trigger exile colored permanent
- Ulamog {10}: cast trigger exile 2 permanents, indestructible 10/10
"""
from typing import Optional
from data.card import Card, Tag
from engine.game_state import GameState
from apl.match_apl import MatchAPL
from engine.match_state import safe_power, safe_toughness, has_ward

KARN       = "Karn, the Great Creator"
UGIN       = "Ugin, Eye of the Storms"
TKS        = "Thought-Knot Seer"
DEVOURER   = "Devourer of Destiny"
ULAMOG     = "Ulamog, the Ceaseless Hunger"
MYCOSPAWN  = "Sowing Mycospawn"
KOZ_CMD    = "Kozilek's Command"
DISMEMBER  = "Dismember"
EXP_MAP    = "Expedition Map"
TALISMAN_R = "Talisman of Resilience"
TALISMAN_I = "Talisman of Impulse"
RELIC      = "Relic of Progenitus"
MIND_STONE = "Mind Stone"
FLESHRAKER = "Glaring Fleshraker"
WAIL       = "Warping Wail"
ALL_IS_DUST = "All Is Dust"
EMRAKUL    = "Emrakul, the Promised End"
CHALICE    = "Chalice of the Void"
TRINISPHERE = "Trinisphere"
BOULDER    = "Giant's Boulder"

TRON_PIECES = {"Urza's Tower", "Urza's Mine", "Urza's Power Plant"}
BIG_THREATS = {UGIN, DEVOURER, ULAMOG}


class EldraziTronMatchAPL(MatchAPL):
    name = "Eldrazi Tron"
    win_condition_damage = 20
    max_turns = 12

    # R5: opt into planeswalker loyalty (design 1.5). The existing one-shot
    # Karn/Ugin blocks in main_phase_match are LEFT INTACT (so gate-OFF Tron is
    # byte-identical, NR-3a) -- with the gate ON the match_runner additionally
    # ticks loyalty / fires ultimates / admits the attack-the-walker branch on
    # top of those one-shots, making the walkers LIVE.
    WANTS_PW_LOYALTY = True

    def choose_pw_ability(self, pw, gs, opp_gs) -> int:
        """Karn/Ugin loyalty policy. Tron is a grindy ramp deck: tick UP to
        protect the walker and bank toward the ultimate, fire the ultimate as
        soon as it is affordable. Zero-RNG, deterministic."""
        from engine.planeswalkers import (PLANESWALKER_ABILITIES,
                                          PLANESWALKER_ULTIMATES)
        name = getattr(pw, "name", "")
        abilities = PLANESWALKER_ABILITIES.get(name, {})
        if not abilities:
            return 0
        loyalty = getattr(pw, "loyalty", 0) or 0
        ult = PLANESWALKER_ULTIMATES.get(name)
        if ult is not None and loyalty + ult >= 0:
            return ult
        plus = [c for c in abilities if c > 0]
        if plus:
            return max(plus)
        affordable = [c for c in abilities if loyalty + c >= 0]
        return max(affordable) if affordable else 0

    def __init__(self):
        self._tron_online = False
        self._karn_wishes_used = 0
        self._cheap_deck = None      # is the opponent a deck of one- and two-drops?
        self._tks_on_board_last_turn = 0  # track TKS count for death trigger

    def _opponent_is_cheap(self, opponent):
        """Average mana value of the opponent's spells is under two (Prowess, Energy,
        Affinity): Trinisphere is the card against them. Known from the matchup, so every
        zone is counted."""
        if self._cheap_deck is None and opponent is not None:
            z = opponent.zones
            spells = [c for c in list(z.library) + list(z.hand) + list(z.graveyard)
                      + list(z.battlefield) if not c.is_land() and "Token" not in c.name]
            if len(spells) >= 20:
                self._cheap_deck = sum(getattr(c, "cmc", 0) or 0 for c in spells) / len(spells) < 1.7
        return bool(self._cheap_deck)

    def _count_tron_pieces(self, gs):
        """Count unique Tron pieces on battlefield."""
        pieces = set()
        for c in gs.zones.battlefield:
            if c.name in TRON_PIECES:
                pieces.add(c.name)
        return len(pieces)

    def _tron_mana_bonus(self, gs):
        """With all 3 Tron pieces, each produces 2 extra mana (total 7 from 3 lands).
        Also count Eldrazi Temple (+1), Ugin's Labyrinth (+1 if imprinted), Talismans (+1 each)."""
        bonus = 0
        pieces = self._count_tron_pieces(gs)
        if pieces == 3:
            self._tron_online = True
            bonus += 4  # 3 lands produce 7 total (normally 3), so +4 extra
        
        for c in gs.zones.battlefield:
            name = c.name or ''
            if 'Eldrazi Temple' in name:
                bonus += 1
            elif "Ugin's Labyrinth" in name:
                has_imprint = any(getattr(x, 'cmc', 0) >= 7 for x in gs.zones.exile)
                if has_imprint: bonus += 1
            elif 'Talisman' in name or name == MIND_STONE:
                bonus += 1
        return bonus

    def keep(self, hand, mulligans, on_play):
        """Playbook: Keep hands with Tron assembly potential or early interaction."""
        if len(hand) <= 4: return True
        lands = sum(1 for c in hand if c.is_land())
        tron = len(set(c.name for c in hand if c.name in TRON_PIECES))
        maps = sum(1 for c in hand if c.name == EXP_MAP)
        threats = sum(1 for c in hand if c.name in (KARN, UGIN, DEVOURER, ULAMOG, TKS))
        ramp = sum(1 for c in hand if 'Talisman' in (c.name or ''))
        
        if lands == 0: return False
        if tron >= 2 and (maps >= 1 or tron == 3): return True  # Tron assembly
        if tron >= 2 and threats >= 1: return True
        if lands >= 3 and threats >= 1 and ramp >= 1: return True
        if maps >= 1 and lands >= 2 and threats >= 1: return True
        if 2 <= lands <= 5 and len(hand) - lands >= 2: return True
        return mulligans >= 2

    def bottom(self, hand, n):
        # Keep Tron pieces and threats, bottom excess lands and duplicates
        lands = sorted([c for c in hand if c.is_land()], key=lambda c: c.name)
        spells = sorted([c for c in hand if not c.is_land()],
                        key=lambda c: -getattr(c, 'cmc', 0))
        return (lands[4:] + spells)[:n]

    def main_phase(self, gs): self.main_phase_match(gs, None)

    def main_phase_match(self, gs, opponent):
        self._play_land_if_able(gs)
        gs.tap_lands()
        gs.mana_pool.flex += self._tron_mana_bonus(gs)
        avail = gs.mana_pool.total()

        # 0a. Trinisphere ({3}) against a deck of one- and two-drops. The pilot never cast
        # the copy in its own main deck.
        if (self._opponent_is_cheap(opponent)
                and not any(c.name == TRINISPHERE for c in gs.zones.battlefield)):
            for c in list(gs.zones.hand):
                if c.name == TRINISPHERE and gs.mana_pool.can_pay("{3}", 3):
                    gs.cast_spell(c)
                    avail = gs.mana_pool.total()
                    break

        # 0. Chalice of the Void for X = 1 ({X}{X} = 2 mana): the cheap decks' one-drops.
        # ponytail: always X = 1; our own Expedition Map is then dead too (a real cost).
        # Pick X from the opponent's deck if another number starts to matter.
        if not any(c.name == CHALICE for c in gs.zones.battlefield):
            for c in list(gs.zones.hand):
                if c.name == CHALICE and gs.mana_pool.can_pay("{2}", 2):
                    gs.mana_pool.pay("{2}", 2)
                    c._chalice_x = 1
                    gs.cast_spell(c)
                    avail = gs.mana_pool.total()
                    break

        # 1. Expedition Map — sacrifice to find Tron piece ({1}, {T}, sac)
        if self._count_tron_pieces(gs) < 3:
            for c in list(gs.zones.hand):
                if c.name == EXP_MAP and avail >= 1 and gs.mana_pool.can_pay("{1}", 1):
                    gs.mana_pool.pay("{1}", 1)
                    gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                    avail = gs.mana_pool.total()
                    on_board = {x.name for x in gs.zones.battlefield if x.name in TRON_PIECES}
                    in_hand = {x.name for x in gs.zones.hand if x.name in TRON_PIECES}
                    want = [x for x in gs.zones.library
                            if x.name in TRON_PIECES and x.name not in on_board | in_hand]
                    piece = want[0] if want else next((x for x in gs.zones.library if x.is_land()), None)
                    if piece is not None:
                        gs.zones.library.remove(piece)
                        gs.zones.hand.append(piece)
                    gs._log(f"  Expedition Map: search for Tron piece ({self._count_tron_pieces(gs)+1}/3)")
                    break
        
        # Deploy Expedition Map for next turn if not searching this turn
        for c in list(gs.zones.hand):
            if c.name == EXP_MAP and avail >= 1:
                gs.cast_spell(c); avail = gs.mana_pool.total()
                break

        # 2. Talismans — ramp
        for c in list(gs.zones.hand):
            if ('Talisman' in (c.name or '') or c.name == MIND_STONE) and avail >= 2:
                gs.cast_spell(c); avail = gs.mana_pool.total()
                break

        # 3. Removal — Dismember (pay 4 life for free) or Kozilek's Command
        if opponent:
            opp_cr = [c for c in opponent.zones.battlefield
                     if not c.is_land() and c.has(Tag.CREATURE) and safe_power(c) >= 2
                     and not has_ward(c)]
            if opp_cr:
                target = max(opp_cr, key=lambda x: safe_power(x))
                # Dismember: {1}{B/P}{B/P} = 1 mana + 4 life, deals -5/-5
                for c in list(gs.zones.hand):
                    if c.name == DISMEMBER and avail >= 1 and gs.mana_pool.can_pay("{1}", 1):
                        gs.mana_pool.pay("{1}", 1)
                        gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                        gs.life -= 4  # pay Phyrexian mana
                        avail = gs.mana_pool.total()
                        if safe_toughness(target) <= 5 and target in opponent.zones.battlefield:
                            opponent.zones.battlefield.remove(target)
                            opponent.zones.graveyard.append(target)
                            gs._log(f"  Dismember: kill {target.name} (paid 4 life)")
                        break

        # 3b. Warping Wail ({1}{C}): exile target creature with power or toughness 1 or less.
        if opponent:
            small = [c for c in opponent.zones.battlefield
                     if not c.is_land() and c.has(Tag.CREATURE)
                     and (safe_power(c) <= 1 or safe_toughness(c) <= 1)]
            if small:
                for c in list(gs.zones.hand):
                    if c.name == WAIL and gs.mana_pool.total() >= 2:
                        gs.cast_spell(c)
                        if c not in gs.zones.hand and not getattr(gs, "last_cast_countered", False):
                            t = max(small, key=lambda x: (getattr(x, 'cmc', 0), safe_power(x)))
                            if t in opponent.zones.battlefield:
                                opponent.zones.battlefield.remove(t)
                                opponent.zones.exile.append(t)
                                gs._log(f"  Warping Wail: exile {t.name}")
                            self._colorless_cast(gs)
                        avail = gs.mana_pool.total()
                        break

        # 3c. All Is Dust ({7}): each player sacrifices every colored permanent. Ours are colorless.
        if opponent:
            colored = [c for c in opponent.zones.battlefield if not c.is_land() and getattr(c, "colors", None)]
            if len(colored) >= 2:
                for c in list(gs.zones.hand):
                    if c.name == ALL_IS_DUST and gs.mana_pool.total() >= 7:
                        gs.cast_spell(c)
                        if c not in gs.zones.hand and not getattr(gs, "last_cast_countered", False):
                            for t in colored:
                                if t in opponent.zones.battlefield:
                                    opponent.zones.battlefield.remove(t)
                                    opponent.zones.graveyard.append(t)
                            gs._log(f"  All Is Dust: opponent sacrifices {len(colored)} colored permanents")
                            self._colorless_cast(gs)
                        avail = gs.mana_pool.total()
                        break

        # 3d. Glaring Fleshraker ({2}{C}) early: every colorless spell after it is a Spawn and a damage.
        for c in list(gs.zones.hand):
            if c.name == FLESHRAKER and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)
                avail = gs.mana_pool.total()
                break

        # 4. Thought-Knot Seer ({3}{C}) — ETB: exile card from opponent's hand
        for c in list(gs.zones.hand):
            if c.name == TKS and avail >= 4:
                gs.cast_spell(c)
                if opponent and opponent.zones.hand:
                    # Exile their best card (highest CMC)
                    best = max(opponent.zones.hand, key=lambda x: getattr(x, 'cmc', 0))
                    opponent.zones.hand.remove(best)
                    opponent.zones.exile.append(best)
                    gs._log(f"  TKS: exile {best.name} from opponent's hand")
                self._colorless_cast(gs, creature=True)
                avail = gs.mana_pool.total()
                break

        # 5. Karn, the Great Creator ({4}) — fetch silver bullet from SB
        for c in list(gs.zones.hand):
            if (c.name == KARN and avail >= 4
                    and not any(x.name == KARN for x in gs.zones.battlefield)):       # legendary
                gs.cast_spell(c)
                # -2: an artifact from the sideboard. Against a cheap deck that is
                # Trinisphere, a real card now; otherwise still a drawn card.
                # ponytail: the sideboard is not visible to the pilot, so the Trinisphere
                # is assumed to be there (it is in both Tron lists); Ensnaring Bridge and
                # the other bullets are not modelled.
                wished = None
                if (self._opponent_is_cheap(opponent) and not getattr(gs, "last_cast_countered", False)
                        and not any(x.name == TRINISPHERE
                                    for x in list(gs.zones.battlefield) + list(gs.zones.hand))):
                    import contextlib, io
                    from data.deck import load_deck_from_text
                    with contextlib.redirect_stdout(io.StringIO()):
                        wished = load_deck_from_text("1 " + TRINISPHERE)[0][0]
                    gs.zones.hand.append(wished)
                    if gs.mana_pool.can_pay("{3}", 3):
                        gs.cast_spell(wished)
                else:
                    gs.zones.draw(1)
                self._karn_wishes_used += 1
                gs._log(f"  Karn: fetch {wished.name if wished else 'a card'} from SB (wish #{self._karn_wishes_used})")
                # +1 passive: opponent's artifacts can't activate abilities (Stony Silence effect)
                avail = gs.mana_pool.total()
                break

        # 6. Sowing Mycospawn ({3}{G}) — cast trigger: land to battlefield
        for c in list(gs.zones.hand):
            if c.name == MYCOSPAWN and avail >= 4:
                gs.cast_spell(c)
                gs.mana_pool.flex += 1  # simulate new land
                gs._log(f"  Mycospawn: 3/3 + land to battlefield")
                avail = gs.mana_pool.total()
                break

        # 7. Ugin PW ({7}) — cast trigger exile, static exile on colorless cast
        for c in list(gs.zones.hand):
            if (c.name == UGIN and avail >= 7
                    and not any(x.name == UGIN for x in gs.zones.battlefield)        # legendary
                    and not any(x.name == DEVOURER for x in gs.zones.hand)):         # body first
                gs.mana_pool.pay("{7}", 7)      # was: bonus mana only, lands left untapped
                gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                c.turn_entered = gs.turn
                if opponent:
                    targets = [x for x in opponent.zones.battlefield
                               if not x.is_land() and not has_ward(x)]
                    if targets:
                        t = max(targets, key=lambda x: safe_power(x))
                        opponent.zones.battlefield.remove(t)
                        opponent.zones.exile.append(t)
                        gs._log(f"  Ugin CAST: exile {t.name}")
                avail = gs.mana_pool.total()
                break

        # 8. Devourer of Destiny ({5}{C}{C}) — cast trigger exile colored permanent
        for c in list(gs.zones.hand):
            if c.name == DEVOURER and avail >= 7:
                gs.mana_pool.pay("{7}", 7)      # was: bonus mana only, lands left untapped
                gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                c.turn_entered = gs.turn; c.summoning_sickness = True
                if opponent:
                    targets = [x for x in opponent.zones.battlefield
                               if not x.is_land() and not has_ward(x)]
                    if targets:
                        t = max(targets, key=lambda x: safe_power(x))
                        opponent.zones.battlefield.remove(t)
                        opponent.zones.exile.append(t)
                        gs._log(f"  Devourer CAST: exile {t.name}")
                self._colorless_cast(gs, creature=True)
                avail = gs.mana_pool.total()
                break

        # 9. Ulamog ({10}) — cast trigger: exile 2 target permanents, indestructible 10/10
        for c in list(gs.zones.hand):
            if c.name == ULAMOG and avail >= 10:
                gs.mana_pool.pay("{10}", 10)
                gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                c.turn_entered = gs.turn; c.summoning_sickness = True
                if opponent:
                    for _ in range(2):
                        targets = [x for x in opponent.zones.battlefield]
                        if targets:
                            t = max(targets, key=lambda x: safe_power(x) if x.has(Tag.CREATURE) else 0)
                            opponent.zones.battlefield.remove(t)
                            opponent.zones.exile.append(t)
                            gs._log(f"  Ulamog CAST: exile {t.name}")
                avail = gs.mana_pool.total()
                break

        # 10. Kozilek's Command ({X}{C}{C}) — flexible: tokens, scry+draw, exile creature
        for c in list(gs.zones.hand):
            if c.name == KOZ_CMD and avail >= 3:
                x_val = avail - 2
                gs.mana_pool.pay("{%d}" % avail, avail)
                gs.zones.hand.remove(c); gs.zones.graveyard.append(c)
                if opponent:
                    # Mode: exile creature MV <= X
                    opp_cr = [x for x in opponent.zones.battlefield
                             if x.has(Tag.CREATURE) and not x.is_land()
                             and getattr(x, 'cmc', 0) <= x_val and not has_ward(x)]
                    if opp_cr:
                        t = max(opp_cr, key=lambda x: safe_power(x))
                        opponent.zones.battlefield.remove(t)
                        opponent.zones.exile.append(t)
                        gs._log(f"  Koz Command X={x_val}: exile {t.name} + scry+draw")
                    else:
                        gs._log(f"  Koz Command X={x_val}: {x_val} Spawn tokens + scry+draw")
                gs.zones.draw(1)  # scry + draw mode
                self._colorless_cast(gs)
                break

        # 10b. Emrakul, the Promised End: {13}, {1} less per card type in our graveyard.
        for c in list(gs.zones.hand):
            if c.name == EMRAKUL:
                types = set()
                for g in gs.zones.graveyard:
                    tl = (getattr(g, 'type_line', '') or '').lower()
                    for t in ('creature', 'instant', 'sorcery', 'artifact', 'enchantment', 'land', 'planeswalker', 'kindred'):
                        if t in tl:
                            types.add(t)
                cost = 13 - len(types)
                if gs.mana_pool.total() >= cost:
                    gs.mana_pool.pay("{%d}" % cost, cost)
                    gs.zones.hand.remove(c); gs.zones.battlefield.append(c)
                    c.turn_entered = gs.turn; c.summoning_sickness = True
                    gs._log(f"  Emrakul, the Promised End for {cost}")
                    self._colorless_cast(gs, creature=True)
                break

        # 11. Fill remaining
        for c in list(gs.zones.hand):
            if c.has(Tag.CREATURE) and c.name not in BIG_THREATS:
                if gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    gs.cast_spell(c)

    def declare_attackers(self, gs, opponent):
        """Attack with big Eldrazi. Ulamog attack trigger: exile opp top 20.
        Oracle (Ulamog, the Ceaseless Hunger):
          "Whenever Ulamog attacks, defending player exiles the top twenty
           cards of their library."
        """
        attackers = [c for c in gs.zones.battlefield
                     if not c.is_land() and c.has(Tag.CREATURE)
                     and not getattr(c, 'summoning_sickness', False)
                     and not getattr(c, 'tapped', False)]
        for a in attackers:
            if a.name == ULAMOG and opponent:
                exiled = min(20, len(opponent.zones.library))
                for _ in range(exiled):
                    if opponent.zones.library:
                        card = opponent.zones.library.pop(0)
                        opponent.zones.exile.append(card)
                if exiled > 0:
                    gs._log(f"  Ulamog attack: exile {exiled} from opp library")
        return attackers

    def _colorless_cast(self, gs, creature=False):
        """Glaring Fleshraker: a colorless spell cast makes a 0/1 Eldrazi Spawn; that Spawn,
        and any other colorless creature entering, is 1 damage to each opponent."""
        rakers = sum(1 for c in gs.zones.battlefield if c.name == FLESHRAKER)
        if not rakers:
            return
        for _ in range(rakers):
            gs._make_token("Eldrazi Spawn", "0", "1", "Token Creature - Eldrazi Spawn")
        entered = rakers + (1 if creature else 0)
        gs.damage_dealt += rakers * entered
        gs._log(f"  Glaring Fleshraker: {rakers} Spawn, {rakers * entered} damage")

    def respond_to_spell(self, gs, opponent, spell): return None

    def end_step_actions(self, gs, opponent):
        """TKS death trigger: when TKS leaves battlefield, opponent draws a card.
        Oracle (Thought-Knot Seer):
          "When this creature enters, target opponent reveals hand; you exile
           a nonland card. When TKS leaves the battlefield, target opponent
           draws a card."
        Track TKS count each turn; each missing TKS = opponent (BE) draws 1.
        """
        tks_now = sum(1 for c in gs.zones.battlefield if c.name == TKS)
        tks_died = max(0, self._tks_on_board_last_turn - tks_now)
        if tks_died > 0 and opponent:
            for _ in range(tks_died):
                opponent.zones.draw(1)
            gs._log(f"  TKS leaves: opp draws {tks_died} card(s) (oracle trigger)")
        self._tks_on_board_last_turn = tks_now

    def _play_land_if_able(self, gs):
        """Priority: complete Tron > Labyrinth > Temple > other."""
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played: return
        # Find which Tron pieces are missing
        on_board = set(c.name for c in gs.zones.battlefield if c.name in TRON_PIECES)
        missing = TRON_PIECES - on_board
        def score(c):
            if c.name in missing: return 0  # complete Tron first
            if 'labyrinth' in (c.name or '').lower(): return 1
            if 'temple' in (c.name or '').lower(): return 2
            return 5
        best = min(lands, key=score)
        gs.play_land(best)
        # Labyrinth imprint
        if "ugin's labyrinth" in (best.name or '').lower():
            big = [c for c in gs.zones.hand if getattr(c, 'cmc', 0) >= 7 and not c.is_land()]
            if big:
                gs.zones.hand.remove(big[0]); gs.zones.exile.append(big[0])
                gs._log(f"  Labyrinth imprint: exile {big[0].name}")
