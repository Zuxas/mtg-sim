"""
apl/broodscale_combo_match.py -- Broodscale Combo (Modern) match pilot

Deck: decks/broodscale_combo_modern.txt (a real list: MTGO Challenge winner, 2026-11-23).

Why this file exists: `broodscale` pointed at decks/gruul_broodscale_modern.txt, an invented
"representative" list (mana dorks, Grumgully) with a 50-line pilot that said of itself that it
"does NOT model the infinite Broodscale loop". scripts/pilot_audit.py: 10% wins against Boros
Energy, Glaring Fleshraker and Kozilek's Command never cast. The archetype is one of the most
played in the recorded results, so every pairing against it was wrong.

The combo (oracle text checked):
  Basking Broodscale  {1}{G}: Adapt 1. Whenever one or more +1/+1 counters are put on it,
                      create a 0/1 Eldrazi Spawn with "Sacrifice this token: Add {C}."
  Blade of the Bloodchief  Whenever a creature dies, put a +1/+1 counter on equipped
                      creature. Equip {1}.
  Broodscale wearing the Blade: sacrifice a Spawn (add {C}) -> a creature died -> counter on
  Broodscale -> new Spawn. Repeat: any amount of colorless mana and of +1/+1 counters.
  It starts from any creature dying, or from Adapt.

How the pilot plays:
  1. Dig for the two pieces: Ancient Stirrings, Malevolent Rumble, Urza's Saga (chapter III
     fetches the Blade).
  2. Assemble and run the loop as soon as it can.
  3. Otherwise play the fair Eldrazi game: Sowing Mycospawn, Dismember, Kozilek's Command,
     the big Eldrazi off Eldrazi Temple and Ugin's Labyrinth.
"""
from __future__ import annotations
from data.card import Tag
from engine.game_state import GameState
from engine.match_state import safe_power
from apl.match_apl import MatchAPL

BROODSCALE = "Basking Broodscale"
BLADE      = "Blade of the Bloodchief"
STIRRINGS  = "Ancient Stirrings"
RUMBLE     = "Malevolent Rumble"
SAGA       = "Urza's Saga"
KCOMMAND   = "Kozilek's Command"
DISMEMBER  = "Dismember"
MYCOSPAWN  = "Sowing Mycospawn"
EMRAKUL    = "Emrakul, the Promised End"
DEVOURER   = "Devourer of Destiny"
SIRE       = "Sire of Seven Deaths"
SPAWN      = "Eldrazi Spawn"

BIG_ELDRAZI = (SIRE, DEVOURER, EMRAKUL)
# Cards the pilot resolves itself, so the engine handlers do not also run. The handlers pick
# the wrong card for this deck (Rumble takes the most expensive permanent, i.e. Emrakul over
# Broodscale) or do something the card does not (Kozilek's Command as 2 damage to everything).
PILOT_RESOLVED = frozenset({STIRRINGS, RUMBLE, KCOMMAND, DISMEMBER})

LOOP_COUNTERS = 40      # "arbitrarily large", kept finite
LOOP_MANA     = 20


def _is_spawn(c):
    return c.name == SPAWN


def _creatures(gs):
    return [c for c in gs.zones.battlefield if not c.is_land() and c.has(Tag.CREATURE)]


class BroodscaleComboMatchAPL(MatchAPL):
    name = "Broodscale Combo"
    ARCHETYPE = "combo"
    win_condition_damage = 20
    max_turns = 20

    def __init__(self):
        # per-game state (match_engine snapshots and restores it between games)
        self._saga_lore = {}        # id(Saga card) -> lore counters
        self._blade_on = None       # the creature wearing the Blade
        self._looped = False
        self._last_turn = 0

    # ---- Mulligan ----------------------------------------------------------
    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 5:
            return True
        lands = sum(1 for c in hand if c.is_land())
        if lands < 2 or lands > 5:
            return False
        action = sum(1 for c in hand if c.name in (BROODSCALE, STIRRINGS, RUMBLE, SAGA, BLADE, MYCOSPAWN))
        return action >= 1 or mulligans >= 1

    def bottom(self, hand, n):
        lands = [c for c in hand if c.is_land()]
        spells = sorted((c for c in hand if not c.is_land()), key=lambda c: -getattr(c, "cmc", 0))
        return (lands[4:] + spells)[:n]

    # ---- Turn --------------------------------------------------------------
    def main_phase(self, gs: GameState):
        self.main_phase_match(gs, None)

    def main_phase_match(self, gs: GameState, opponent: GameState):
        # A turn number that went backwards is a new game. match_engine restores the pilot
        # between games; the goldfish runner reuses it as it is, and a stale `_looped` meant
        # the loop ran in the first game only.
        if gs.turn < self._last_turn:
            self._saga_lore, self._blade_on, self._looped = {}, None, False
        self._last_turn = gs.turn
        self._opp_gs = opponent
        if opponent is not None:
            gs._match_opp = opponent
        gs.resolved_by_pilot = PILOT_RESOLVED
        self._play_land_if_able(gs)
        self._advance_sagas(gs)
        gs.tap_lands()

        self._dig(gs, STIRRINGS)
        self._dig(gs, RUMBLE)
        self._cast_named(gs, BROODSCALE)
        self._cast_named(gs, BLADE)
        if self._try_loop(gs, opponent):
            self._spend_loop_mana(gs, opponent)
            return

        # Fair game.
        if opponent is not None:
            self._dismember(gs, opponent)
        self._cast_named(gs, MYCOSPAWN)
        for name in BIG_ELDRAZI:
            self._cast_named(gs, name)
        if opponent is not None:
            self._kozileks_command(gs, opponent)
        self._adapt(gs)

    # ---- Digging -----------------------------------------------------------
    def _want(self, gs, c) -> int:
        """How much the deck wants this card right now (higher is better)."""
        have = {x.name for x in gs.zones.hand} | {x.name for x in gs.zones.battlefield}
        lands = sum(1 for x in gs.zones.battlefield if x.is_land())
        if c.name == BROODSCALE:
            return 100 if BROODSCALE not in have else 30
        if c.name == BLADE:
            return 95 if BLADE not in have else 5
        if c.name == SAGA:
            return 90 if BLADE not in have else 40
        if c.is_land():
            return 80 if lands < 3 else 20
        if c.name == KCOMMAND:
            return 50
        if c.name == MYCOSPAWN:
            return 45
        if c.name in BIG_ELDRAZI:
            return 35 if lands >= 4 else 10
        return 15

    def _dig(self, gs: GameState, name: str):
        for c in list(gs.zones.hand):
            if c.name != name or not gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                continue
            if not gs.cast_spell(c) or getattr(gs, "last_cast_countered", False):
                return
            if name == STIRRINGS:
                # Top five: may take a colorless card; the rest go to the bottom.
                top = gs.zones.library[:5]
                picks = [x for x in top if not getattr(x, "colors", None)]
                pick = max(picks, key=lambda x: self._want(gs, x)) if picks else None
                for x in top:
                    gs.zones.library.remove(x)
                    (gs.zones.hand if x is pick else gs.zones.library).append(x)
                gs._log("  Ancient Stirrings: take %s" % (pick.name if pick else "nothing"))
            else:
                # Malevolent Rumble: top four, may take a permanent card, rest to the
                # graveyard, and create an Eldrazi Spawn.
                top = [gs.zones.library.pop(0) for _ in range(min(4, len(gs.zones.library)))]
                picks = [x for x in top if not (x.has(Tag.INSTANT) or x.has(Tag.SORCERY))]
                pick = max(picks, key=lambda x: self._want(gs, x)) if picks else None
                for x in top:
                    (gs.zones.hand if x is pick else gs.zones.graveyard).append(x)
                self._make_spawn(gs)
                gs._log("  Malevolent Rumble: take %s, +1 Eldrazi Spawn" % (pick.name if pick else "nothing"))
            return

    def _advance_sagas(self, gs: GameState):
        """Urza's Saga: one lore counter a turn. III fetches the Blade (or another artifact
        that costs 0 or 1) and the Saga is sacrificed.
        ponytail: chapter II (Construct tokens) is not modelled; add it if the fair game
        turns out to matter."""
        for saga in [c for c in gs.zones.battlefield if c.name == SAGA]:
            lore = self._saga_lore.get(id(saga), 0) + 1
            self._saga_lore[id(saga)] = lore
            if lore < 3:
                continue
            have_blade = any(c.name == BLADE for c in gs.zones.battlefield + gs.zones.hand)
            cheap = [c for c in gs.zones.library
                     if "Artifact" in (c.type_line or "") and getattr(c, "cmc", 9) <= 1]
            pick = next((c for c in cheap if c.name == BLADE), None) if not have_blade else None
            pick = pick or (cheap[0] if cheap else None)
            if pick is not None:
                gs.zones.library.remove(pick)
                gs.zones.battlefield.append(pick)
                pick.turn_entered = gs.turn
            gs.zones.battlefield.remove(saga)
            gs.zones.graveyard.append(saga)
            gs._log("  Urza's Saga III: fetch %s" % (pick.name if pick else "nothing"))

    # ---- The loop ----------------------------------------------------------
    def _try_loop(self, gs: GameState, opponent) -> bool:
        if self._looped:
            return False
        brood = next((c for c in gs.zones.battlefield if c.name == BROODSCALE), None)
        blade = next((c for c in gs.zones.battlefield if c.name == BLADE), None)
        if brood is None or blade is None:
            return False
        equipped = self._blade_on is brood
        fodder = next((c for c in _creatures(gs) if c is not brood and (_is_spawn(c) or "Token" in c.name)), None)
        can_adapt = brood.counters == 0
        need = (0 if equipped else 1) + (0 if fodder is not None else 2)
        if fodder is None and not can_adapt:
            return False
        if gs.mana_pool.total() < need:
            return False
        if not equipped:
            gs.mana_pool.pay("{1}", 1)
            self._blade_on = brood
        if fodder is not None:
            gs.zones.battlefield.remove(fodder)          # sacrificed for {C}: a creature died
        else:
            if not gs.mana_pool.can_pay("{1}{G}", 2):
                return False
            gs.mana_pool.pay("{1}{G}", 2)                # Adapt 1
        brood.counters += LOOP_COUNTERS
        gs.mana_pool.flex += LOOP_MANA
        self._looped = True
        # ponytail: the real finish is a huge Kozilek's Command, Emrakul taking the
        # opponent's turn, and an arbitrarily large Broodscale. That is modelled as trample
        # on the Broodscale so one chump blocker does not stop it; model the finish properly
        # if chump-blocking matchups read wrong.
        from engine.keywords import KWTag
        brood.tags.add(KWTag.TRAMPLE)
        gs._log("  BROODSCALE LOOP: Blade of the Bloodchief + Basking Broodscale (+%d counters, %d mana)"
                % (LOOP_COUNTERS, LOOP_MANA))
        return True

    def _spend_loop_mana(self, gs: GameState, opponent):
        if opponent is not None:
            for _ in range(4):
                if not self._kozileks_command(gs, opponent):
                    break
        for name in BIG_ELDRAZI + (MYCOSPAWN,):
            while self._cast_named(gs, name):
                pass

    def _adapt(self, gs: GameState):
        """Spare mana: Adapt for a counter and a Spawn."""
        brood = next((c for c in gs.zones.battlefield if c.name == BROODSCALE), None)
        if brood is not None and brood.counters == 0 and gs.mana_pool.can_pay("{1}{G}", 2):
            gs.mana_pool.pay("{1}{G}", 2)
            brood.counters += 1
            self._make_spawn(gs)
            gs._log("  Basking Broodscale: adapt 1, +1 Eldrazi Spawn")

    # ---- Interaction -------------------------------------------------------
    def _dismember(self, gs: GameState, opponent: GameState):
        """-5/-5: kill the best creature with toughness five or less. Costs {1} and 4 life."""
        for c in list(gs.zones.hand):
            if c.name != DISMEMBER or gs.life <= 6 or gs.mana_pool.total() < 1:
                continue
            from engine.match_state import safe_toughness
            targets = [t for t in _creatures(opponent) if safe_toughness(t) <= 5 and safe_power(t) >= 2]
            if not targets:
                return
            if not gs.cast_spell(c) or getattr(gs, "last_cast_countered", False):
                return
            victim = max(targets, key=lambda t: (safe_power(t), getattr(t, "cmc", 0)))
            if victim in opponent.zones.battlefield:
                opponent.zones.battlefield.remove(victim)
                opponent.zones.graveyard.append(victim)
            gs._log("  Dismember: kill %s" % victim.name)
            return

    def _kozileks_command(self, gs: GameState, opponent: GameState) -> bool:
        """{X}{C}{C}, two modes. Used as: exile the best creature with mana value X or less,
        plus scry-and-draw; with no target, X Spawns plus the draw."""
        for c in list(gs.zones.hand):
            if c.name != KCOMMAND:
                continue
            x = gs.mana_pool.total() - 2
            if x < 1:
                return False
            targets = [t for t in _creatures(opponent) if getattr(t, "cmc", 0) <= x and safe_power(t) >= 2]
            if not targets and x < 2:
                return False
            before = gs.mana_pool.total()
            if not gs.cast_spell(c):
                return False
            spent = before - gs.mana_pool.total()
            extra = min(x, max(0, gs.mana_pool.total()))        # pay X on top of the printed cost
            if extra:
                gs.mana_pool.pay("{%d}" % extra, extra)
            if getattr(gs, "last_cast_countered", False):
                return True
            gs.zones.draw(1)
            if targets:
                victim = max(targets, key=lambda t: (safe_power(t), getattr(t, "cmc", 0)))
                if victim in opponent.zones.battlefield:
                    opponent.zones.battlefield.remove(victim)
                    opponent.zones.exile.append(victim)
                gs._log("  Kozilek's Command X=%d: exile %s, draw" % (extra, victim.name))
            else:
                for _ in range(min(extra, 6)):
                    self._make_spawn(gs)
                gs._log("  Kozilek's Command X=%d: Spawn tokens, draw" % extra)
            return True
        return False

    # ---- Helpers -----------------------------------------------------------
    def _make_spawn(self, gs: GameState):
        return gs._make_token(SPAWN, "0", "1", "Token Creature - Eldrazi Spawn")

    def _cast_named(self, gs: GameState, name: str) -> bool:
        for c in list(gs.zones.hand):
            if c.name == name and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                gs.cast_spell(c)
                return c not in gs.zones.hand
        return False

    def declare_attackers(self, gs: GameState, opponent: GameState):
        attackers = super().declare_attackers(gs, opponent)
        return [c for c in attackers if not _is_spawn(c)]      # 0/1 Spawns stay home

    def _play_land_if_able(self, gs: GameState):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played:
            return
        have_green = any(c.is_land() and ("Forest" in c.name or "Boseiju" in c.name or "Woodland" in c.name)
                         for c in gs.zones.battlefield)
        have_blade = any(c.name == BLADE for c in gs.zones.battlefield + gs.zones.hand)

        def score(c):
            n = c.name
            if n == SAGA and not have_blade:
                return 0                      # start the clock on the Blade
            if not have_green and ("Forest" in n or "Boseiju" in n):
                return 1                      # green for Stirrings, Rumble, Broodscale
            if "Labyrinth" in n or "Temple" in n:
                return 2                      # two mana for Eldrazi
            if n == SAGA:
                return 4
            return 3

        gs.play_land(min(lands, key=score))
