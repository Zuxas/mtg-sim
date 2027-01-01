"""
game_state.py — Core game state and turn structure for mtg-sim

Manages the full turn skeleton, zone transitions, mana pool, ETB triggers,
combat triggers (Adeline, Kytheon, Guide of Souls), and energy counters.

Key card interactions modeled:
  - Adeline, Resplendent Cathar: */4 where * = creatures you control.
    Attack trigger: creates 1/1 tapped attacking Human token.
    That token entering attacking triggers each Guide of Souls in play.
  - Guide of Souls: when a creature enters attacking, gain 1 life + get 1 energy.
    Each Guide of Souls triggers independently (2x GoS = 2 life, 2 energy).
    Attack trigger: spend 3 energy to give Guide +2/+2 until EOT.
  - Kytheon, Hero of Akros: flips to Gideon (4/4 indestructible) when 3+ attack.
  - Thalia's Lieutenant: +1/+1 to all Humans on ETB + grows itself.
  - Champion of the Parish: +1/+1 counter whenever a Human enters.
  - Phantasmal Image: copies highest-power creature on board.
  - Aether Vial: +1 counter each upkeep, deploy creatures for free.
  - Delver of Secrets: flips to 3/2 flyer when 6+ instants/sorceries in deck.
  - Dragon's Rage Channeler: upgrades to 3/3 flyer at delirium (4 card types in GY).
"""

import functools
from engine.zones import leave_battlefield
from enum import Enum
from data.card import Card, Tag
from engine.mana import ManaPool, FETCH_LANDS
from engine.zones import Zones
from engine.keywords import KWTag


# R4 test-only instrumentation, mirrors R1's priority_stack.COUNTERS_CAST and
# R5's planeswalkers fire-count. Pure integer bookkeeping -- no random(), no
# game-state mutation -> determinism preserved. WARP_CAST counts warp-cost
# casts from hand; RECAST_FROM_EXILE counts cast-from-exile recasts (only ever
# reached behind the match warp gate). Non-warp decks never touch these.
# tests/test_r4_warp_lifecycle.py and the behavior-floor exercise read them to
# prove a warp card is genuinely used twice.
WARP_CAST = 0
RECAST_FROM_EXILE = 0


def reset_fire_count() -> None:
    """Reset the R4 warp instrumentation counters (test harness use)."""
    global WARP_CAST, RECAST_FROM_EXILE
    WARP_CAST = 0
    RECAST_FROM_EXILE = 0


# Per-card cost-reduction rules. Each entry: (card_name, reducer_fn(card, gs))
# returns the number of generic mana to subtract from card.cmc.
def _gy_instant_sorcery_count(gs) -> int:
    return sum(
        1 for c in gs.zones.graveyard
        if "instant" in (c.type_line or "").lower()
        or "sorcery" in (c.type_line or "").lower()
    )


def _biggest_elemental_cmc_on_board(gs) -> int:
    best = 0
    for c in gs.zones.battlefield:
        if "elemental" in (c.type_line or "").lower() and c.cmc and c.cmc > best:
            best = int(c.cmc)
    return best


def _artifact_count_on_board(gs) -> int:
    """Affinity for artifacts: {1} less per artifact you control."""
    return sum(
        1 for c in gs.zones.battlefield
        if "artifact" in (c.type_line or "").lower()
    )


_COST_REDUCTIONS = {
    # 'Hearth Elemental': costs {X} less per instant/sorcery in your GY
    "Hearth Elemental": _gy_instant_sorcery_count,
    # 'Eddymurk Crab': costs {1} less per instant/sorcery in your GY
    "Eddymurk Crab":    _gy_instant_sorcery_count,
    # 'Sunderflock': costs {X} less where X = greatest mana value
    # among Elementals you control
    "Sunderflock":      _biggest_elemental_cmc_on_board,
    # Affinity for artifacts — {1} less per artifact you control.
    # Colored-mana floor is handled by _effective_cmc (never below 1).
    # NOTE: A/B-tested 2026-04-22 — these reducers produce zero WR
    # Δ on the current Izzet Affinity decklist at N=500 because the
    # APL's cast decisions don't route through _effective_cmc, and
    # the deck lacks classic Affinity draw spells (Thoughtcast, etc.).
    # Kept registered for future decklists that would exercise them.
    "Thoughtcast":       _artifact_count_on_board,
    "Thought Monitor":   _artifact_count_on_board,
    "Frogmite":          _artifact_count_on_board,
    "Myr Enforcer":      _artifact_count_on_board,
    "Broadside Bombardiers": _artifact_count_on_board,
    "Somber Hoverguard": _artifact_count_on_board,
    "Cranial Plating":   _artifact_count_on_board,
    "Emry, Lurker of the Loch": _artifact_count_on_board,
    # Improvise — tap artifacts to pay generic; same net cost reduction.
    "Kappa Cannoneer":   _artifact_count_on_board,
    "Metallic Rebuke":   _artifact_count_on_board,
    "Whir of Invention": _artifact_count_on_board,
}


def _effective_cmc(card, gs) -> int:
    """Return card.cmc minus any per-card generic-mana reduction."""
    base = card.cmc or 0
    reducer = _COST_REDUCTIONS.get(card.name)
    if reducer is None:
        return base
    try:
        reduction = reducer(gs)
    except Exception:
        return base
    # Never reduce below 1 (colored-mana floor approximation)
    return max(1, base - reduction)


def _priority_stack_enabled(gs) -> bool:
    """R1 gate (design 1.3): True iff EITHER the caster's own APL OR the
    opponent's APL declares WANTS_PRIORITY_STACK = True.

    Pure getattr reads + booleans -- no mutation, no random(). On the goldfish
    / match_runner paths the _self_apl / _match_opp_apl attributes are absent,
    so both getattr() calls return None and this returns False -> the legacy
    synchronous counter window runs unchanged (bit-identical)."""
    self_apl = getattr(gs, '_self_apl', None)
    opp_apl = getattr(gs, '_match_opp_apl', None)
    return bool(getattr(self_apl, 'WANTS_PRIORITY_STACK', False)
                or getattr(opp_apl, 'WANTS_PRIORITY_STACK', False))


# Lord-effect registry: name -> (tribe_lowercased, +power, +toughness).
# 'tribe' is matched via substring on type_line so 'merfolk' hits
# 'Creature — Merfolk Wizard', 'Token Creature — Merfolk', etc.
# Only self-excluding Lords — the card itself doesn't buff itself (real
# MTG rule: these cards say "OTHER creatures").
_LORD_EFFECTS: dict = {
    "Deepchannel Duelist": ("merfolk", 1, 1),
    # Future tribes slot in here. Example:
    # "Thalia's Lieutenant": ("human", 1, 1),
}


class Phase(str, Enum):
    UNTAP   = "untap"
    UPKEEP  = "upkeep"
    DRAW    = "draw"
    MAIN1   = "main1"
    COMBAT  = "combat"
    MAIN2   = "main2"
    END     = "end"


@functools.lru_cache(maxsize=None)
def _extra_land_plays(type_line: str, oracle_text: str) -> int:
    """Extra land plays a permanent with this text grants (see
    GameState._EXTRA_LAND for what counts)."""
    if "class" in type_line.lower().split():
        return 0
    for line in oracle_text.lower().split("\n"):
        for phrase, k in GameState._EXTRA_LAND:
            if line.startswith(phrase):
                return k
    return 0


class GameState:
    """
    Full game state for one goldfish game.

    Attributes
    ----------
    turn          : current turn number (1-based)
    phase         : current Phase
    damage_dealt  : cumulative damage to opponent
    land_played   : True when no land play is left this turn (see land_plays_allowed)
    mana_pool     : ManaPool — floating mana available
    zones         : ZoneManager — all zones (library, hand, battlefield, etc.)
    energy        : energy counters (Guide of Souls mechanic)
    life          : our life total (for lifelink tracking)
    """

    # "You may play an additional land on each of your turns" (CR 305.2).
    # Read from the oracle text of what is on the battlefield right now, so the
    # allowance appears and disappears with the permanent. Only a line that
    # STARTS with the sentence counts: a condition in front of it ("As long as
    # you control another Elf, ...", a level or station threshold, an ability
    # that grants it) is not modeled, so those cards give nothing. Class cards
    # are skipped for the same reason (the line belongs to a level).
    # Not covered: "additional land this turn" one-shots, "each player may".
    _EXTRA_LAND = (
        ("you may play two additional lands on each of your turns", 2),
        ("you may play an additional land on each of your turns", 1),
    )

    @classmethod
    def _extra_land_plays(cls, card) -> int:
        # read on every land-play check, for every permanent: cache per text
        return _extra_land_plays(getattr(card, "type_line", "") or "",
                                 getattr(card, "oracle_text", "") or "")

    @property
    def land_plays_allowed(self) -> int:
        return 1 + sum(self._extra_land_plays(c) for c in self.zones.battlefield)

    def can_play_land(self) -> bool:
        return self.lands_played_this_turn < self.land_plays_allowed

    def lands_from_graveyard(self) -> bool:
        """Is a "You may play lands from your graveyard" permanent out?
        (Icetill Explorer, Crucible of Worlds, Ramunap Excavator, ...) Same
        rule as the extra land play: the line must start with the sentence."""
        return any(line.startswith("you may play lands from your graveyard")
                   for c in self.zones.battlefield
                   for line in (getattr(c, "oracle_text", "") or "").lower().split("\n"))

    def playable_lands(self) -> list:
        """Every land play_land() would accept right now; the pilot picks."""
        if not self.can_play_land():
            return []
        lands = [c for c in self.zones.hand if c.is_land()]
        if self.lands_from_graveyard():
            lands += [c for c in self.zones.graveyard if c.is_land()]
        return lands

    # The old one-drop flag. Reading it means "no land play left"; writing
    # False gives the turn's plays back, writing True uses them all up.
    # Only turn start may write False (tests/test_land_plays.py checks that
    # no APL or handler does).
    @property
    def land_played(self) -> bool:
        return not self.can_play_land()

    @land_played.setter
    def land_played(self, used: bool):
        self.lands_played_this_turn = self.land_plays_allowed if used else 0

    def __init__(self, mainboard: list, on_play: bool = True):
        self.mainboard    = mainboard
        self.on_play      = on_play
        self.turn         = 0
        self.phase        = Phase.UNTAP
        self.damage_dealt = 0
        self.mana_pool    = ManaPool()
        self.zones        = Zones()
        self.lands_played_this_turn = 0
        self.revolt_this_turn = False
        self.energy       = 0
        self.life         = 20
        self.noncreature_spells_this_turn = 0  # for prowess
        self.spells_cast_this_turn = 0  # total — for Cosmogrand Zenith
        self.innocence_drew_this_turn = False  # Enduring Innocence 1/turn
        self._land_entered_this_turn = False  # Landfall gate (#119)
        self._log_lines   = []
        self._verbose     = False

    def new_game(self):
        """Reset state for a fresh game (called after mulligan)."""
        self.turn         = 0
        self.damage_dealt = 0
        self.land_played  = False
        self.energy       = 0
        self.life         = 20
        self.noncreature_spells_this_turn = 0
        self.spells_cast_this_turn = 0
        self.innocence_drew_this_turn = False
        self._land_entered_this_turn = False
        self.mana_pool.empty()
        self._log_lines   = []

    def _log(self, msg: str):
        self._log_lines.append(msg)
        if self._verbose:
            print(msg)

    def has_won(self, win_damage: int = 20) -> bool:
        return self.damage_dealt >= win_damage

    def snapshot(self) -> dict:
        """Capture board state as ML feature dict. Called at end of each turn."""
        try:
            bf   = self.zones.battlefield
            hand = self.zones.hand

            def is_land(c):
                return hasattr(c, 'is_land') and callable(c.is_land) and c.is_land()

            def power_of(c):
                try:
                    ep = getattr(c, 'effective_power', None)
                    if callable(ep): return ep()
                    return int(c.power or 0)
                except Exception:
                    return 0

            KEY_CARDS = [
                "Thalia, Guardian of Thraben", "Champion of the Parish",
                "Thalia's Lieutenant",         "Adeline, Resplendent Cathar",
                "Guide of Souls",              "Cavern of Souls",
                "Esper Sentinel",              "Kytheon, Hero of Akros",
            ]

            lands_bf   = [c for c in bf if is_land(c)]
            total_pwr  = min(sum(power_of(c) for c in bf), 40)

            snap = {
                # Core features
                "turn":              self.turn,
                "damage_dealt":      self.damage_dealt,
                "creatures_in_play": len(bf),
                "total_power":       total_pwr,
                "lands_in_play":     len(lands_bf),
                "hand_size":         len(hand),
                "life":              self.life,
                "energy":            getattr(self, 'energy', 0),
                "mulligans":         getattr(self, '_mulligans', 0),
                "hand_creatures":    sum(1 for c in hand if not is_land(c)),
                "hand_lands":        sum(1 for c in hand if is_land(c)),
                # Richer features — milestone damage thresholds
                "dmg_by_t2":         getattr(self, '_dmg_by_t2', 0),
                "dmg_by_t3":         getattr(self, '_dmg_by_t3', 0),
                "dmg_by_t4":         getattr(self, '_dmg_by_t4', 0),
                # Creatures lost (removed by opponent effects)
                "creatures_lost":    getattr(self, '_creatures_lost', 0),
                # Whether we have a T1 play / T2 play (sequencing quality)
                "had_t1_creature":   getattr(self, '_had_t1_creature', 0),
                "had_t2_creature":   getattr(self, '_had_t2_creature', 0),
                # Tempo: average creatures per turn so far
                "avg_creatures_per_turn": round(
                    getattr(self, '_total_creature_turns', 0) / max(1, self.turn), 2),
            }
            for name in KEY_CARDS:
                key = f"has_{name.split(',')[0].lower().replace(' ','_')}"
                snap[key] = int(any(c.name == name for c in bf))
            return snap
        except Exception:
            return {"turn": getattr(self, 'turn', 0),
                    "damage_dealt": getattr(self, 'damage_dealt', 0)}

    # Convenience accessors used by APLs
    def hand(self) -> list:
        return self.zones.hand

    def battlefield(self) -> list:
        return self.zones.battlefield

    def graveyard(self) -> list:
        return self.zones.graveyard


    # -----------------------------------------------------------------------
    # Turn structure
    # -----------------------------------------------------------------------

    def run_turn(self):
        """Begin a new turn: untap, upkeep, draw. Main phases and combat
        are driven by the APL runner (base_apl.run_game) so it can insert
        decisions between phases."""
        self.turn += 1
        self.noncreature_spells_this_turn = 0
        self.spells_cast_this_turn = 0
        self.innocence_drew_this_turn = False
        self._land_entered_this_turn = False  # reset Landfall gate (#119)
        # Reset until-end-of-turn battle-cry grants (Reckless Pyrosurfer
        # landfall instances) accumulated last turn.
        for c in self.zones.battlefield:
            if getattr(c, "_battle_cry_instances", 0):
                c._battle_cry_instances = 0
        self._untap()
        self._upkeep()
        self._draw()
        # Track milestone damage and tempo features for ML
        self._update_ml_trackers()

    def _untap(self):
        self.phase = Phase.UNTAP
        self.land_played = False
        self.mana_pool.empty()
        for card in self.zones.battlefield:
            # Exerted permanents skip one untap
            if getattr(card, '_exerted', False):
                card._exerted = False
                continue
            card.tapped = False
            card.summoning_sickness = False
        self._log(f"T{self.turn} — untap ({len(self.zones.lands_on_battlefield())} lands)")

    def _upkeep(self):
        """Goldfish upkeep: the real upkeep step plus one shortcut."""
        self.phase = Phase.UPKEEP
        # Goldfish shortcut, NOT an upkeep mechanic: Treasures are never held,
        # so sacrifice them all now for mana. The match loop does not do this
        # (mana does not carry from upkeep to main, and a real player holds
        # them): there, match_runner._turn_pool counts them into the turn's
        # mana and pay_mana sacrifices one each time its mana is spent.
        self.sacrifice_all_treasures()
        self._upkeep_step()

    def _tick_sagas(self):
        """Each Saga gets its lore counter (rules: after the draw step, as the
        precombat main phase begins)."""
        from engine.sagas import is_saga, tick_saga
        # Iterate over a snapshot: a Saga can remove itself on its last chapter.
        for card in list(self.zones.battlefield):
            if is_saga(card):
                tick_saga(card, self)

    def _upkeep_step(self, sagas: bool = True):
        """What actually happens at the start of the active player's turn.
        Called by _upkeep() and by the match loops (#184). A caller that has
        a draw step between upkeep and main passes sagas=False and calls
        _tick_sagas() after the draw."""
        from engine.keywords import KWTag
        from engine.card_effects import reset_per_turn_effects

        # Reset per-turn card effect counters (Monument to Endurance
        # mode tracker, Kumano bonus flag, etc.)
        reset_per_turn_effects(self)
        if hasattr(self, "_pending_kumano_bonus"):
            self._pending_kumano_bonus = False

        if sagas:
            self._tick_sagas()

        for card in self.zones.battlefield:
            # Aether Vial: +1 counter each upkeep
            if card.name == "Aether Vial":
                card.counters += 1
                self._log(f"  Aether Vial: {card.counters} counter(s)")

            # Delver of Secrets: flip to 3/2 flying if enough instants/sorceries
            elif card.name == "Delver of Secrets" and not getattr(card, "_flipped", False):
                spells = sum(
                    1 for c in self.zones.library + self.zones.graveyard
                    if "instant" in c.type_line.lower() or "sorcery" in c.type_line.lower()
                )
                if spells >= 6:
                    card._flipped  = True
                    card.power     = "3"
                    card.toughness = "2"
                    card.type_line = "Creature — Human Insect"
                    card.tags.add(KWTag.FLYING)
                    self._log("  Delver flips → 3/2 flying")

        self._check_continuous()

    _CARD_TYPES = ("artifact", "battle", "creature", "enchantment", "instant",
                   "kindred", "land", "planeswalker", "sorcery")

    def card_types_in_graveyard(self) -> int:
        """How many card types are among cards in the graveyard (delirium
        wants four). An artifact creature counts for both."""
        seen = set()
        for c in self.zones.graveyard:
            front = (c.type_line or "").lower().split("//")[0]
            seen.update(t for t in self._CARD_TYPES if t in front.split())
        return len(seen)

    def _opp_life_now(self) -> int:
        """The opponent's life: the other player's in a match, 20 minus the
        damage dealt against a goldfish."""
        if getattr(self, "_opp_life", None) is not None:
            return self._opp_life          # set by the match loop at combat
        opp = getattr(self, "_match_opp", None)
        return opp.life if opp is not None else 20 - self.damage_dealt

    @staticmethod
    def _set_bonus(card, flag, on, power, toughness, tags):
        """Switch a conditional +P/+T and keywords on or off, once per change.

        Only keywords this switched on are taken away again: one the card
        already had from something else stays. The flag and the bonus travel
        with the card, so a card that left the battlefield with the bonus on
        is put right by the next check: taken off in the graveyard, and
        matched to the condition again once it is back.
        ponytail: tags are a plain set, so a keyword another effect grants
        AFTER this switched the same one on is lost when this switches off.
        Needs per-source keyword tracking engine-wide to fix."""
        if on == getattr(card, flag, False):
            return False
        setattr(card, flag, on)
        sign = 1 if on else -1
        if power or toughness:
            card.power = str(int(card.power or 0) + sign * power)
            card.toughness = str(int(card.toughness or 0) + sign * toughness)
        if on:
            added = {t for t in tags if t not in card.tags}
            card.tags |= added
            setattr(card, flag + "_tags", added)
        else:
            card.tags -= getattr(card, flag + "_tags", set())
        return True

    def _tokens_cease(self):
        """Rule 111.7: a token that left the battlefield ceases to exist.
        Zone changes append straight to the graveyard list (combat deaths,
        handlers, Zones.destroy), so dead tokens used to stay there and
        count for delirium, mana values in the graveyard and anything else
        that reads it. Swept here instead of at each of those sites (#191)."""
        gy = self.zones.graveyard
        def token(c):
            return getattr(c, "is_token", False) or "Token" in (c.type_line or "").split()
        if any(token(c) for c in gy):
            gy[:] = [c for c in gy if not token(c)]

    def _check_continuous(self):
        """Continuous abilities whose condition the engine can evaluate.
        Not upkeep triggers: call wherever the answer matters (start of
        turn, and before combat in the match loop). Set AND unset from the
        condition each time, so the ability goes away if the condition does.
        (engine.keywords leaves these keywords untagged: this sets them.)"""
        self._tokens_cease()
        from engine.keywords import KWTag
        bonus = {   # name: (flag, +power, +toughness, keywords)
            "Warden of the Inner Sky": ("_warden_on", 0, 0, (KWTag.FLYING, KWTag.VIGILANCE)),
            "Bloodghast": ("_ghast_haste", 0, 0, (KWTag.HASTE,)),
            "Wildfire Wickerfolk": ("_delirium", 1, 1, (KWTag.TRAMPLE,)),
            "Aven Heartstabber": ("_five_values", 2, 2, (KWTag.DEATHTOUCH,)),
            "Dragon's Rage Channeler": ("_delirium", 2, 2, (KWTag.FLYING,)),
            "Dragon Rage Channeler": ("_delirium", 2, 2, (KWTag.FLYING,)),
        }
        # A card in the graveyard has no bonus: take it off, so its printed
        # power is what anything looking at the graveyard sees.
        for card in self.zones.graveyard:
            if card.name in bonus:
                self._set_bonus(card, bonus[card.name][0], False, *bonus[card.name][1:])
        cards = [c for c in self.zones.battlefield if c.name in bonus]
        if not cards:
            return                      # nothing to check: skip the card-type scan
        delirium = None
        for card in cards:
            flag, power, toughness, tags = bonus[card.name]
            if card.name == "Warden of the Inner Sky":
                on = (card.counters or 0) >= 3
            elif card.name == "Bloodghast":
                on = self._opp_life_now() <= 10
            elif card.name == "Aven Heartstabber":
                # five or more mana values among cards in your graveyard
                on = len({c.cmc for c in self.zones.graveyard}) >= 5
            else:
                if delirium is None:
                    delirium = self.card_types_in_graveyard() >= 4
                on = delirium
            if self._set_bonus(card, flag, on, power, toughness, tags) and "Channeler" in card.name:
                self._log("  DRC delirium → 3/3 flying" if on else "  DRC loses delirium → 1/1")

    def _draw(self):
        self.phase = Phase.DRAW
        if not (self.turn == 1 and self.on_play):
            self.zones.draw(1)


    def run_combat(self):
        """
        Combat phase — called by APL runner between main phases.
        
        Correct turn order: untap → upkeep → draw → MAIN1 → COMBAT → MAIN2 → end
        """
        self.phase = Phase.COMBAT
        self.check_state_based_actions()
        self._do_combat()

    def _do_combat(self):
        """
        Combat with accurate card-specific trigger modeling.

        Trigger ordering (as you'd order them in real Magic):
          1. All creatures declared as attackers
          2. Adeline trigger: create 1/1 tapped attacking Human token
          3. That token entering attacking fires each Guide of Souls:
             gain 1 life + get 1 energy (per Guide, independently)
          4. Guide of Souls attack trigger resolves:
             if 3+ energy, spend 3 to give Guide +2/+2 until EOT
             2x Guide of Souls: each can trigger if you have 6 energy total
          5. Kytheon flips to Gideon (4/4) if 3+ creatures attack
          6. Combat damage step: sum effective_power of all attackers
          7. Guide of Souls flying damage trigger: draw a card
        """
        from engine.keywords import KWTag

        # Refresh static abilities (Adeline */4 scaling)
        self._apply_static_abilities()

        attackers = [
            c for c in self.zones.creatures_on_battlefield()
            if not c.summoning_sickness or KWTag.HASTE in c.tags
        ]
        if not attackers:
            return

        # ── 1. Adeline trigger ─────────────────────────────────────────────
        adeline = next((c for c in attackers
                        if c.name == "Adeline, Resplendent Cathar"), None)
        if adeline:
            token = self._make_token("Human Token", "1", "1", "Creature — Human")
            token.summoning_sickness = False   # enters tapped and attacking
            attackers.append(token)
            self._log("  Adeline: created 1/1 attacking Human token")
            # Note: Guide of Souls trigger fires via _apply_existing_board_etb in _make_token

        # ── 3. Guide of Souls attack trigger: handled by APL ──────────────
        # Per oracle: "Whenever Guide of Souls attacks, you may pay 3E. If
        # you do, target attacking creature gets +2/+2 and gains flying
        # until end of turn." The TARGET is "attacking creature", not
        # Guide-self -- best implementation is to pump the highest-power
        # attacker. APL handles via _handle_guide_attack_pump(gs, 'main')
        # in BorosEnergyAPL.main_phase. Engine self-pump (which both
        # double-fired AND targeted the wrong creature) removed 2026-04-27
        # per spec harness/specs/2026-04-27-guide-attack-trigger-fix.md.

        # ── Gran-Gran attack trigger: whenever Gran-Gran becomes tapped,
        # draw a card, then discard a card. Discard fires any on-discard
        # triggers (e.g. Monument to Endurance drain).
        gran_grans = [c for c in attackers if c.name == "Gran-Gran"]
        for gg in gran_grans:
            if not self.zones.library:
                continue
            self.zones.draw(1)
            if not self.zones.hand:
                continue
            # Discard preference: excess lands first, then lowest-impact
            lands = [c for c in self.zones.hand if c.is_land()]
            victim = lands[-1] if lands else self.zones.hand[-1]
            self.zones.hand.remove(victim)
            self.zones.graveyard.append(victim)
            self._log(f"  Gran-Gran taps: draw 1, discard {victim.name}")
            from engine.card_effects import on_discard_event
            on_discard_event(self, victim)

        # ── Kytheon: flip when HE attacks + 2 other creatures also attack ─
        kytheon = next((c for c in self.zones.battlefield
                        if c.name == "Kytheon, Hero of Akros"
                        and not getattr(c, "_flipped", False)), None)
        kytheon_in_combat = kytheon is not None and kytheon in attackers
        if kytheon_in_combat and len(attackers) >= 3:  # himself + 2 others
            kytheon._flipped   = True
            kytheon.name       = "Gideon, Battle-Forged"
            kytheon.power      = "4"
            kytheon.toughness  = "4"
            kytheon.type_line  = "Legendary Planeswalker — Gideon"
            kytheon.tags.add(KWTag.INDESTRUCTIBLE)
            self._log("  Kytheon flips → Gideon, Battle-Forged (4/4 indestructible)")

        # Already-flipped Gideon attacks as 4/4 indestructible
        gideon = next((c for c in self.zones.battlefield
                       if c.name == "Gideon, Battle-Forged"
                       and getattr(c, "_flipped", False)
                       and not c.summoning_sickness), None)
        if gideon and gideon not in attackers:
            attackers.append(gideon)

        # ── Coppercoat Vanguard: other Humans get +1/+0 during combat ONLY ─
        # Track which cards got boosted so we can undo it after damage
        vanguards = [c for c in self.zones.battlefield
                     if c.name == "Coppercoat Vanguard"]
        coppercoat_boosted = []
        if vanguards:
            bonus = len(vanguards)
            for c in attackers:
                if "human" in c.type_line.lower() and c.name != "Coppercoat Vanguard":
                    c.counters += bonus
                    coppercoat_boosted.append((c, bonus))
            self._log(f"  Coppercoat Vanguard: +{bonus}/+0 to attacking Humans (temporary)")

        # ── Voice of Victory: Mobilize 2 — 2 tapped attacking 1/1 Warriors ─
        # Tokens are sacrificed at beginning of NEXT end step
        for vov in [c for c in attackers if c.name == "Voice of Victory"]:
            for _ in range(2):
                token = self._make_token("Warrior Token", "1", "1", "Creature — Warrior")
                token.summoning_sickness = False
                token._sacrifice_at_eot = True   # mark for end-step sacrifice
                attackers.append(token)
            self._log("  Voice of Victory: Mobilize 2 → 2x 1/1 Warrior tokens (sacrifice at EOT)")

        # ── Mutavault: pay {1} to attack as 2/2 all-types creature ───────
        mutavault = next((c for c in self.zones.battlefield
                          if c.name == "Mutavault"
                          and not c.has(Tag.CREATURE)), None)
        if mutavault and self.mana_pool.total() >= 1:
            self.mana_pool.pay("", 1)
            mutavault.power     = "2"
            mutavault.toughness = "2"
            mutavault.type_line = "Land Creature"
            mutavault.tags.add(Tag.CREATURE)
            mutavault._revert_at_eot = True   # revert to land at end of turn
            mutavault.summoning_sickness = False
            attackers.append(mutavault)
            self._log("  Mutavault: activated → 2/2, attacks (reverts to land at EOT)")

        # ── Restless lands: activate them into attackers ─────────────────
        restless = self.activate_restless_lands()
        attackers.extend(restless)

        # ── Fable of the Mirror-Breaker Goblin Shaman token: "Whenever
        #    this token attacks, create a Treasure token." The trigger is
        #    flagged (_treasure_on_attack) on the token when Fable's
        #    chapter I resolves (engine/sagas.py:_fable_chapter_i). This
        #    is the goldfish-side wiring; match mode models the same
        #    trigger in apl/jeskai_blink_match.py. The Treasure is
        #    auto-sacrificed for mana at the next upkeep (real ramp).
        for c in attackers:
            if getattr(c, "_treasure_on_attack", False):
                self.make_treasure_token()
                self._log(f"  {c.name} attacks: create Treasure")

        # ── Battle cry (rule 702.92): "Whenever this creature attacks,
        #    each OTHER attacking creature gets +1/+0 until end of turn."
        #    Fires here, AFTER mobilize / Mutavault / restless attackers are
        #    all assembled, so mobilize tokens correctly receive the bonus.
        #    Static battle cry (Signal Pest, Sanguine Evangelist) = 1
        #    instance. Reckless Pyrosurfer gains 1 instance per landfall this
        #    turn (c._battle_cry_instances, set in card_effects.on_landfall);
        #    each instance triggers separately. +1/+0 is power-only, so we
        #    edit the power string (NOT counters, which would add toughness)
        #    and restore it post-combat -- mirrors the Slickshot pattern.
        _STATIC_BATTLE_CRY = {"Signal Pest", "Sanguine Evangelist"}

        def _bc_instances(c):
            return (1 if c.name in _STATIC_BATTLE_CRY else 0) \
                + getattr(c, "_battle_cry_instances", 0)

        battlecry_boosted = []   # (card, orig_power_str)
        total_bc = sum(_bc_instances(c) for c in attackers)
        if total_bc:
            for c in attackers:
                # each OTHER attacker: total instances minus this creature's
                # own (a creature's battle cry never pumps itself)
                bonus = total_bc - _bc_instances(c)
                if bonus <= 0:
                    continue
                try:
                    orig = c.power
                    c.power = str(int(c.power) + bonus)
                    battlecry_boosted.append((c, orig))
                except (ValueError, TypeError):
                    pass
            self._log(f"  Battle cry: {total_bc} instance(s) total -> "
                      f"each other attacker +1/+0 per instance")

        # ── Prowess: +1/+1 per noncreature spell cast this turn ─────
        # Standard Prowess: +1/+1 per spell (via counters, reversed post-combat).
        # Slickshot Show-Off: +2/+0 per spell (power only, not toughness).
        #   Uses direct power string edit so toughness is unaffected.
        prowess_boosted   = []   # (card, counter_bonus) — counters reversed post-combat
        slickshot_boosted = []   # (card, orig_power_str) — power string restored post-combat

        _SLICKSHOT_CARDS = {"Slickshot Show-Off"}   # +2/+0 per noncreature spell

        if self.noncreature_spells_this_turn > 0:
            n = self.noncreature_spells_this_turn
            for c in attackers:
                if c.name in _SLICKSHOT_CARDS:
                    # +2/+0 per noncreature spell — power only, toughness unchanged
                    try:
                        orig = c.power
                        c.power = str(int(c.power) + n * 2)
                        slickshot_boosted.append((c, orig))
                    except (ValueError, TypeError):
                        pass
                elif KWTag.PROWESS in c.tags:
                    c.counters += n
                    prowess_boosted.append((c, n))
            if slickshot_boosted:
                self._log(f"  Slickshot: +{n*2}/+0 (power only) from {n} spell(s)")
            if prowess_boosted:
                self._log(f"  Prowess: +{n}/+{n} to {len(prowess_boosted)} creature(s)")

        # ── 5. Combat damage — two steps for first strike / double strike ─
        # First strike damage step: any creature with FIRST_STRIKE or
        # DOUBLE_STRIKE deals damage now. Regular-strike creatures wait.
        first_strikers = [
            c for c in attackers
            if KWTag.FIRST_STRIKE in c.tags or KWTag.DOUBLE_STRIKE in c.tags
        ]
        # Regular damage step: any creature without FIRST_STRIKE deals
        # damage now. Double-strikers (which have both tags effectively)
        # deal damage AGAIN here.
        regular_strikers = [
            c for c in attackers
            if KWTag.FIRST_STRIKE not in c.tags or KWTag.DOUBLE_STRIKE in c.tags
        ]

        fs_damage = sum(c.effective_power() for c in first_strikers)
        reg_damage = sum(c.effective_power() for c in regular_strikers)
        damage = fs_damage + reg_damage

        # Lifelink: each damaging creature with LIFELINK gains life
        # equal to the damage it dealt (applied as life in goldfish
        # even though we count damage_dealt for wins — keeps combat
        # consistent with match mode).
        lifelink_gain = 0
        for c in first_strikers + regular_strikers:
            if KWTag.LIFELINK in c.tags:
                lifelink_gain += c.effective_power()
        if lifelink_gain:
            self.life += lifelink_gain

        if damage:
            self.damage_dealt += damage
            strike_note = ""
            if first_strikers:
                strike_note = f" (FS: {fs_damage}, REG: {reg_damage})"
            self._log(f"  Attack: {damage} dmg ({self.damage_dealt} total) "
                      f"[{len(attackers)} attackers]{strike_note}")
            if lifelink_gain:
                self._log(f"  Lifelink: +{lifelink_gain} life ({self.life})")

        # ── Post-damage cleanup ────────────────────────────────────────────
        # Remove prowess bonus (temporary until EOT, but counters is permanent in our model)
        for card, bonus in prowess_boosted:
            card.counters -= bonus
        # Restore Slickshot Show-Off power to pre-combat value
        for card, orig_power in slickshot_boosted:
            card.power = orig_power
        # Restore battle-cry power bonus (+1/+0 lasts until EOT, but power is
        # only consumed in the damage calc above; restore to keep state clean)
        for card, orig_power in battlecry_boosted:
            card.power = orig_power

        # ── Post-damage cleanup ────────────────────────────────────────────
        # Remove temporary Coppercoat Vanguard bonus
        for card, bonus in coppercoat_boosted:
            card.counters -= bonus

        # ── Guide of Souls flying damage trigger: draw a card ─────────────
        flying_attackers = [c for c in attackers
                            if KWTag.FLYING in c.tags and c.effective_power() > 0]
        if flying_attackers:
            drawn = self.zones.draw(1)
            if drawn:
                self._log(f"  Guide of Souls flying trigger: drew {drawn[0].name}")

    def _end(self):
        self.phase = Phase.END
        self.mana_pool.empty()
        self._end_of_turn_effects()

        # Warp: exile any creature that was cast for its warp cost.
        # 'Exile this creature at the beginning of the next end step.'
        self._tick_warp()

    def _end_of_turn_effects(self):
        """A goldfish turn's end: end-step triggers, then cleanup. The match
        loop has no _end(); match_runner calls the two halves itself, with the
        other player's end-step actions in between."""
        self._end_step_triggers()
        self._cleanup_step()

    def _end_step_triggers(self):
        """Beginning of this player's end step: their own triggers."""
        # Sacrifice Voice of Victory Warrior tokens (Mobilize — sac at EOT)
        to_sacrifice = [c for c in self.zones.battlefield
                        if getattr(c, "_sacrifice_at_eot", False)]
        for card in to_sacrifice:
            leave_battlefield(self, card)
            self._log(f"  EOT: sacrificed {card.name} (Mobilize)")

        # Impending: tick time counters on Overlord-cycle permanents
        # cast for their impending cost. When counters hit 0, the
        # permanent becomes a creature.
        self._tick_impending()

    def _cleanup_step(self):
        """Cleanup step: "until end of turn" effects on this battlefield end."""
        self.revolt_this_turn = False
        self._tokens_cease()
        # "Until end of turn" pumps wear off (card_handlers_verified._pump_eot)
        for card in self.zones.battlefield:
            bonus = getattr(card, "_pump_until_eot", 0)
            if bonus:
                card.counters -= bonus
                card._pump_until_eot = 0

        # "Can't be blocked this turn" (Escape Tunnel) ends
        for card in self.zones.battlefield:
            if getattr(card, "_unblockable_until_eot", False):
                card.tags.discard(KWTag.UNBLOCKABLE)
                card._unblockable_until_eot = False

        # Revert Mutavault / Restless lands back to non-creature lands
        for card in self.zones.battlefield:
            if not getattr(card, "_revert_at_eot", False):
                continue
            card.power      = None
            card.toughness  = None
            # Strip the appended " Creature" from type_line
            card.type_line  = card.type_line.replace(" Creature", "")
            card.tags.discard(Tag.CREATURE)
            card.tags.discard(KWTag.DEATHTOUCH)
            card.tags.discard(KWTag.FLYING)
            card.tags.discard(KWTag.MENACE)
            card.tags.discard(KWTag.TRAMPLE)
            card._revert_at_eot = False
            self._log(f"  EOT: {card.name} reverts to land")


    def _update_ml_trackers(self):
        """Track milestone features for richer ML training data."""
        bf = self.zones.battlefield

        # Milestone damage snapshots
        if self.turn == 2:
            self._dmg_by_t2 = self.damage_dealt
        elif self.turn == 3:
            self._dmg_by_t3 = self.damage_dealt
        elif self.turn == 4:
            self._dmg_by_t4 = self.damage_dealt

        # Did we have a creature by T1/T2?
        creatures_now = sum(1 for c in bf
                            if hasattr(c, 'has') and not
                            (hasattr(c, 'is_land') and c.is_land()))
        if self.turn == 1 and creatures_now >= 1:
            self._had_t1_creature = 1
        if self.turn == 2 and creatures_now >= 1:
            self._had_t2_creature = 1

        # Cumulative creature-turns (for avg_creatures_per_turn)
        if not hasattr(self, '_total_creature_turns'):
            self._total_creature_turns = 0
        self._total_creature_turns += creatures_now

    def _make_token(self, name: str, power: str, toughness: str,
                    type_line: str) -> Card:
        """Create a token, place it on the battlefield, fire its ETB triggers."""
        token = Card(
            name=name, mana_cost="", cmc=0,
            type_line=type_line, oracle_text="",
            power=power, toughness=toughness, colors=[],
        )
        token.tags.add(Tag.CREATURE)
        token.summoning_sickness = True
        token.turn_entered = self.turn
        self.zones.battlefield.append(token)
        self._fire_etb_triggers(token)
        return token

    # Impending registry (Duskmourn Overlord cycle). Each entry:
    #   name → (impending_cmc, time_counter_count)
    # Impending cost is paid instead of hard cost; the card enters with
    # the given number of time counters and isn't a creature until the
    # last is removed. ETB 'enters or attacks' triggers still fire on
    # impending cast (the ETB part). The 'attacks' half can only trigger
    # after counters run out and it's a creature.
    _IMPENDING_SPECS = {
        # Hauntwoods: Impending 4—{1}{G}{G} = 3 mana
        "Overlord of the Hauntwoods":   (3, 4),
        # Boilerbilges: Impending 4—{2}{R}{R} = 4 mana
        "Overlord of the Boilerbilges": (4, 4),
        # Balemurk: Impending 5—{1}{B} = 2 mana
        "Overlord of the Balemurk":     (2, 5),
    }

    # ─────────────────────────────────────────────────────────────────────
    # Warp keyword (EOE 2026): alternate cheaper cast cost.
    # 'You may cast this card from your hand for its warp cost. Exile this
    #  creature at the beginning of the next end step, then you may cast
    #  it from exile on a later turn.'
    # The card enters as a normal creature (full P/T, all keywords, ETB
    # triggers fire). At the beginning of the next end step it goes to
    # exile, and (in real Magic) can be hardcast from there later.
    # We don't currently support cast-from-warp-exile (sim-equivalent: it
    # just disappears and you draw fresh copies). Modeling the Warp ENTRY
    # is the main correctness win.
    # ─────────────────────────────────────────────────────────────────────
    _WARP_CARDS = {
        # name: (warp_cost_str, warp_cmc)
        "Quantum Riddler":      ("{1}{U}", 2),  # full {3}{U}{U} CMC 5; warp {1}{U}
        "Starbreach Whale":     ("{1}{U}", 2),  # full {4}{U} CMC 5; warp {1}{U}
        "Starfield Shepherd":   ("{1}{W}", 2),  # full {3}{W}{W}; warp {1}{W}
        # Removed 2026-06-29: Close Encounter / Gravitic Herald / Warped Tusker
        # were NOT Warp-keyword cards (verified against scryfall_oracle_cards.json
        # -- none has a "Warp {cost}" line; they were erroneous auto-generated
        # entries). They were latent no-ops (no APL/driver warp-casts them), so
        # removal is byte-identical in practice. Only braced, verified Warp-
        # keyword cards remain in this map.
        "Knight Luminary":      ("{1}{W}", 2),  # full {3}{W}; warp {1}{W}
        # Pinnacle Emissary (EOE, Izzet Affinity): full {1}{U}{R} CMC 3; warp {U/R}.
        # BRACED so parse_cost actually reads the pip and the warp cost VALIDATES +
        # is PAID (legacy entries above use the unbraced "1U" form, which parse_cost
        # silently reads as zero-cost -> warp is free for them; see IMPERFECTIONS
        # warp-cost-unbraced-no-op). Hybrid {U/R} resolves to U (mana.py first-color rule).
        "Pinnacle Emissary":    ("{U/R}", 1),
    }

    def cast_spell_warp(self, card: Card) -> bool:
        """Cast a card for its Warp cost. Card enters battlefield normally
        (full P/T, ETB fires); at next end step it exiles. Returns True
        if cast succeeded."""
        spec = self._WARP_CARDS.get(card.name)
        if spec is None:
            return False
        warp_cost_str, warp_cmc = spec
        if not self.can_pay_mana(warp_cost_str, warp_cmc):
            return False
        if card not in self.zones.hand:
            return False
        # High Noon / Voice of Victory locks still apply
        opp = getattr(self, "_match_opp", None)
        high_noon_in_play = (
            any(c.name == "High Noon" for c in self.zones.battlefield)
            or (opp is not None
                and any(c.name == "High Noon" for c in opp.zones.battlefield))
        )
        if high_noon_in_play and self.spells_cast_this_turn >= 1:
            return False
        if (opp is not None
                and getattr(self, "_is_reactive_cast", False)
                and any(c.name == "Voice of Victory" for c in opp.zones.battlefield)):
            return False
        # Pay the warp cost (cheaper than full)
        self.pay_mana(warp_cost_str, warp_cmc)
        self.spells_cast_this_turn += 1
        # Card enters battlefield normally as a creature
        self.zones.play_from_hand(card)
        card.turn_entered = self.turn
        from engine.keywords import KWTag
        if card.has(Tag.CREATURE) and KWTag.HASTE not in card.tags:
            card.summoning_sickness = True
        # Mark for end-step exile
        card._warp_cast = True
        global WARP_CAST
        WARP_CAST += 1
        # Fire ETB normally (Quantum Riddler's draw, Starbreach's surveil, etc.)
        self._fire_etb_triggers(card)
        self._log(f"  Cast {card.name} via Warp ({warp_cost_str}, exiles next end step)")
        # Cosmogrand 2nd-spell trigger still applies
        if self.spells_cast_this_turn == 2:
            from engine.card_effects import on_cosmogrand_second_spell
            on_cosmogrand_second_spell(self)
        self.check_state_based_actions()
        return True

    def _tick_warp(self):
        """End-step: exile any battlefield creature cast via Warp.
        In real Magic the card is exiled and can be hardcast later from
        exile; here we just send it to exile and don't track recast (4-of
        deck consistency means a fresh copy gets drawn anyway)."""
        for c in list(self.zones.battlefield):
            if getattr(c, "_warp_cast", False):
                leave_battlefield(self, c, "exile")
                c._warp_cast = False  # clear so it doesn't re-fire
                # R4: mark the exiled card for cast-from-exile on a LATER
                # turn ('then you may cast it from exile on a later turn').
                # These two markers are INERT for the goldfish path (which
                # never recasts from exile); they are read only by
                # cast_spell_from_warp_exile under the match warp gate, so
                # goldfish observable behavior is byte-identical.
                c._warp_recastable = True
                c._warp_exiled_turn = self.turn
                self._log(f"  EOT: {c.name} (warp) exiled")

    def cast_spell_from_warp_exile(self, card: Card) -> bool:
        """Recast a warp-exiled card from exile for its FULL normal mana
        cost (card.mana_cost -- NOT the cheaper warp cost).

        Per the Warp reminder: 'then you may cast it from exile on a later
        turn.' This reuses cast_spell so the full payment + counter window
        + (R1) priority-stack routing all apply unchanged -- we do NOT
        duplicate them, and we do NOT use put_into_play (which would cheat
        past cost and the counter/stack window).

        Legal ONLY when:
          - the card was warp-exiled (card._warp_recastable), AND
          - the card is in the flat exile list, AND
          - we are on a LATER turn than the one it was exiled on
            (self.turn > card._warp_exiled_turn). Illegal on the exile
            turn itself.

        Mechanism: temporarily move the card from the flat exile list into
        hand so cast_spell's normal hand path runs, then clear the warp
        markers so the card cannot loop / be recast a second time. Returns
        True if the recast was cast (resolved OR countered -- both consume
        the one-shot recast); False if it was not legal or could not be
        paid (in which case the card is restored to exile, still
        recastable)."""
        if not getattr(card, "_warp_recastable", False):
            return False
        if card not in self.zones.exile:
            return False
        if self.turn <= getattr(card, "_warp_exiled_turn", self.turn):
            return False
        # Move from the flat exile list into hand so cast_spell's normal
        # payment + counter + stack path can run without modification.
        self.zones.exile.remove(card)
        self.zones.hand.append(card)
        cast = self.cast_spell(card)
        if not cast:
            # Illegal / unpayable -- restore to exile, stay recastable.
            if card in self.zones.hand:
                self.zones.hand.remove(card)
            self.zones.exile.append(card)
            return False
        # Cast was cast (resolved -> battlefield, or countered ->
        # graveyard). cast_spell's countered branch appends to graveyard
        # WITHOUT removing from hand, so defensively clear any hand copy to
        # avoid double-presence (robust across resolve/counter/stack
        # return shapes).
        if card in self.zones.hand:
            self.zones.hand.remove(card)
        # Clear the warp markers so the card cannot loop or be recast
        # again, and make sure _warp_cast is not armed (a resolved body
        # must not re-exile next end step).
        card._warp_recastable = False
        card._warp_exiled_turn = None
        card._warp_cast = False
        global RECAST_FROM_EXILE
        RECAST_FROM_EXILE += 1
        self._log(f"  Recast {card.name} from warp exile "
                  f"(full cost {card.mana_cost})")
        return True

    def cast_spell_impending(self, card: Card) -> bool:
        """Cast a card for its Impending cost. The card enters the
        battlefield with N time counters, is NOT a creature until the
        last is removed. The ETB trigger still fires (Hauntwoods
        creates the Everywhere land token, Boilerbilges deals 4, etc.)"""
        spec = self._IMPENDING_SPECS.get(card.name)
        if spec is None:
            return False
        imp_cmc, counters = spec
        if self.mana_pool.total() < imp_cmc:
            return False
        if card not in self.zones.hand:
            return False
        # Pay generic — impending costs we bundle as flex for simplicity
        self.mana_pool.pay("", imp_cmc)
        self.zones.hand.remove(card)
        self.zones.battlefield.append(card)
        card.turn_entered = self.turn
        card.time_counters = counters
        # Not a creature while impending — strip CREATURE tag
        card._impending_creature = Tag.CREATURE in card.tags
        if card._impending_creature:
            card.tags.discard(Tag.CREATURE)
        self._log(f"  Cast {card.name} (impending for {imp_cmc}, "
                  f"{counters} time counters — enters as enchantment)")
        # Fire the ETB — the 'enters or attacks' trigger applies
        self._fire_etb_triggers(card)
        return True

    def _tick_impending(self):
        """End-of-turn tick: remove one time counter from each impending
        permanent. When counters hit 0, the permanent becomes a creature."""
        for c in list(self.zones.battlefield):
            if c.time_counters > 0:
                c.time_counters -= 1
                if c.time_counters == 0:
                    if getattr(c, "_impending_creature", False):
                        c.tags.add(Tag.CREATURE)
                        c.summoning_sickness = True  # just became a creature
                    self._log(f"  {c.name}: last time counter removed "
                              f"— flips to creature")
                else:
                    self._log(f"  {c.name}: time counter → "
                              f"{c.time_counters}")

    # Registry: name -> (total activation mana, power, toughness, keywords)
    # keywords field accepts: None, a single keyword string, or a tuple of
    # keyword strings. Strings are KWTag values (see engine/keywords.py).
    # Costs are the TOTAL mana value of the animate cost (color-agnostic;
    # the pool pays generic). All P/T/keywords grounded in oracle text.
    _RESTLESS_LANDS = {
        # --- Murders at Karlov Manor / Lost Caverns "Restless" cycle (10) ---
        "Restless Reef":       (4, 4, 4, "deathtouch"),   # {2}{U}{B} 4/4 deathtouch
        "Restless Anchorage":  (3, 2, 3, "flying"),       # {1}{W}{U} 2/3 flying
        "Restless Ridgeline":  (4, 3, 4, None),           # {2}{R}{G} 3/4
        "Restless Vents":      (3, 2, 3, "menace"),       # {1}{B}{R} 2/3 menace
        "Restless Cottage":    (4, 4, 4, None),           # {2}{B}{G} 4/4
        "Restless Fortress":   (4, 1, 4, None),           # {2}{W}{B} 1/4
        "Restless Bivouac":    (3, 2, 2, None),           # {1}{R}{W} 2/2
        "Restless Spire":      (2, 2, 1, None),           # {U}{R} 2/1 (cond. FS, unmodeled)
        "Restless Vinestalk":  (5, 5, 5, "trample"),      # {3}{G}{U} 5/5 trample
        "Restless Prairie":    (4, 3, 3, None),           # {2}{G}{W} 3/3
        # --- Modern / Standard named manlands ---
        "Celestial Colonnade": (5, 4, 4, ("flying", "vigilance")),  # {3}{W}{U} 4/4 flying vigilance
        "Mutavault":           (1, 2, 2, None),           # {1} 2/2 (all creature types)
        "Mishra's Factory":    (1, 2, 2, None),           # {1} 2/2 Assembly-Worker
        "Blinkmoth Nexus":     (1, 1, 1, "flying"),       # {1} 1/1 flying
        "Cave of the Frost Dragon": (5, 3, 4, "flying"),  # {4}{W} 3/4 flying
        "Hive of the Eye Tyrant":   (4, 3, 3, "menace"),  # {3}{B} 3/3 menace
        "Den of the Bugbear":  (4, 3, 2, None),           # {3}{R} 3/2 (atk: Goblin, unmodeled)
        "Hall of Storm Giants": (6, 7, 7, None),          # {5}{U} 7/7 (ward {3} not combat-modeled)
        # Skipped (no clean combat shape):
        #   Lair of the Hydra  -- {X}{G} X/X, variable power (ambiguous)
        #   Inkmoth Nexus      -- {1} 1/1 flying+infect; infect not in KWTag set,
        #                         a flying-only model would misrepresent the card
    }

    def activate_restless_lands(self) -> list:
        """Activate every Restless land we can afford. Returns list of
        newly-active lands (eligible attackers). Call from combat setup
        in both goldfish (_do_combat) and match-mode paths."""
        from engine.keywords import KWTag
        activated = []
        for land in list(self.zones.battlefield):
            if not land.is_land() or land.has(Tag.CREATURE):
                continue
            spec = self._RESTLESS_LANDS.get(land.name)
            if not spec:
                continue
            cost, p, t, kw = spec
            if self.mana_pool.total() < cost:
                continue
            self.mana_pool.pay("", cost)
            land.power = str(p)
            land.toughness = str(t)
            if " Creature" not in land.type_line:
                land.type_line = land.type_line + " Creature"
            land.tags.add(Tag.CREATURE)
            land._revert_at_eot = True
            land.summoning_sickness = False
            # Normalize keyword field: None | str | tuple/list -> tuple of
            # KWTag values. Registry strings are already KWTag values
            # (KWTag.FLYING == "flying"), so they can be added directly.
            if kw is None:
                kws = ()
            elif isinstance(kw, str):
                kws = (kw,)
            else:
                kws = tuple(kw)
            for k in kws:
                land.tags.add(k)
            activated.append(land)
            self._log(f"  {land.name}: activated -> {p}/{t} "
                      f"{' '.join(kws)} (reverts at EOT)")
        return activated

    def make_treasure_token(self) -> Card:
        """Create a Treasure artifact token. Tap + sacrifice: add one
        mana of any color. Auto-sacrificed during _upkeep for +1 flex
        each — goldfish always wants the mana."""
        token = Card(
            name="Treasure Token", mana_cost="", cmc=0,
            type_line="Token Artifact — Treasure", oracle_text="",
            power="", toughness="", colors=[],
        )
        token.turn_entered = self.turn
        self.zones.battlefield.append(token)
        self._log("  Treasure: token created")
        return token

    def sacrifice_all_treasures(self) -> int:
        """Sacrifice every Treasure on the battlefield; add that many
        flex mana to the pool. Returns the count sacrificed."""
        count = 0
        for token in list(self.zones.battlefield):
            if token.name == "Treasure Token":
                leave_battlefield(self, token)
                count += 1
        if count:
            self.mana_pool.flex += count
            self._log(f"  Sacrificed {count} Treasure(s) → +{count} mana "
                      f"(pool: {self.mana_pool.total()})")
        return count

    def _apply_static_abilities(self):
        """
        Continuous/static effects that scale with board state.
        Called before combat and after every ETB.

        Adeline, Resplendent Cathar is */4:
          power  = number of creatures you control (dynamic)
          toughness = 4 (fixed — she is NOT */* )
        The deck has ways to add counters but that's external to her text.

        Lord effects: 'Other creatures of type X get +1/+1'. Registered
        below, applied to matching tribe members via _lord_power_bonus /
        _lord_toughness_bonus attributes (consumed by
        Card.effective_power / effective_toughness).
        """
        bf = self.zones.battlefield
        creature_count = sum(1 for c in bf if c.has(Tag.CREATURE))
        for card in bf:
            if card.name == "Adeline, Resplendent Cathar":
                card.power     = str(max(1, creature_count))
                card.toughness = "4"   # fixed toughness

        # Reset Lord bonuses, then re-apply from scratch.
        for c in bf:
            c._lord_power_bonus = 0
            c._lord_toughness_bonus = 0
        for lord in bf:
            lord_def = _LORD_EFFECTS.get(lord.name)
            if lord_def is None:
                continue
            tribe_lower, p_bonus, t_bonus = lord_def
            for c in bf:
                if c is lord:
                    continue   # "Other" — Lord doesn't buff itself
                if not c.has(Tag.CREATURE):
                    continue
                if tribe_lower in (c.type_line or "").lower():
                    c._lord_power_bonus += p_bonus
                    c._lord_toughness_bonus += t_bonus

    def check_state_based_actions(self):
        """
        State-based actions (Phase 0E) — checked whenever a player would
        receive priority. In practice, after each spell resolves and at
        the start of each phase.

        SBAs implemented:
          1. Creature with effective toughness <= 0 → graveyard
          2. Legend rule: if 2+ legendary permanents share a name, keep newest
          3. Player at 0 or less life → loses (tracked externally)
        """
        changed = True
        while changed:
            changed = False

            # 1. Zero toughness
            for card in list(self.zones.battlefield):
                if card.has(Tag.CREATURE) and card.effective_toughness() <= 0:
                    leave_battlefield(self, card)
                    self._log(f"  SBA: {card.name} dies (0 toughness)")
                    changed = True

            # 2. Legend rule
            seen_legends = {}
            for card in list(self.zones.battlefield):
                if "legendary" in card.type_line.lower():
                    if card.name in seen_legends:
                        # Keep the newer one (higher turn_entered, or later in list)
                        old = seen_legends[card.name]
                        victim = old if old.turn_entered <= card.turn_entered else card
                        if victim in self.zones.battlefield:
                            leave_battlefield(self, victim)
                            self._log(f"  SBA: Legend rule — sacrificed {victim.name}")
                            changed = True
                        seen_legends[card.name] = card
                    else:
                        seen_legends[card.name] = card

    # -----------------------------------------------------------------------
    # APL-facing actions
    # -----------------------------------------------------------------------

    # Card names whose enters and resolution effects the pilot carries out
    # itself. The engine handler for a card listed here is not run, so the
    # effect does not happen twice (the Amulet Titan pilot resolved its cards
    # by hand AND the handlers ran: Arboreal Grazer put in two lands).
    resolved_by_pilot = frozenset()

    # True when the spell most recently passed to cast_spell() was countered. A pilot
    # that carries out a spell's effect itself reads this to know not to.
    # ponytail: a shock land is taken tapped at this life or below, whatever the hand
    # holds. A real pilot weighs the spell it enables; make it a pilot hook if that matters.
    SHOCK_LIFE_FLOOR = 4
    last_cast_countered = False

    def can_pay_mana(self, mana_cost: str, cmc: float) -> bool:
        """Can this player pay the cost right now? Unlike mana_pool.can_cast,
        this knows the life total, so a Phyrexian pip cannot be paid with life
        the player does not have (#16)."""
        self.mana_pool.life_available = self.life
        return self.mana_pool.can_cast(mana_cost, cmc)

    def _with_own_discount(self, card, pay):
        """Run can_pay_mana / pay_mana for this card with its own "costs {X}
        less" applied (_COST_REDUCTIONS: Hearth Elemental, Eddymurk Crab,
        Sunderflock, the affinity cards).

        The pool reads a cost from the mana_cost string and takes generic
        mana off only through pool.cost_reduction, so passing a smaller cmc
        did nothing: these discounts were computed and never applied.

        The card's discount is ADDED to whatever is already on the pool
        ("spells you cast cost {1} less" permanents are a separate
        reduction and stack)."""
        own = int((card.cmc or 0) - _effective_cmc(card, self))
        prev = self.mana_pool.cost_reduction
        self.mana_pool.cost_reduction = prev + own
        try:
            return pay(card.mana_cost, card.cmc)
        finally:
            self.mana_pool.cost_reduction = prev

    def can_cast(self, card) -> bool:
        """Can this card be paid for right now, its own discount included?
        (mana_pool.can_cast(card.mana_cost, card.cmc) does not know it.)"""
        return self._with_own_discount(card, self.can_pay_mana)

    def pay_mana(self, mana_cost: str, cmc: float) -> bool:
        """Pay a cost from the pool and take any Phyrexian life off the player.
        The one place a real mana cost is paid: cast_spell, warp, counterspells
        and the reactive windows all come through here."""
        self.mana_pool.life_available = self.life
        held = self.mana_pool.treasure
        if not self.mana_pool.pay(mana_cost, cmc):
            return False
        self.life -= self.mana_pool.life_paid
        if self.mana_pool.treasure < held:
            self._sacrifice_treasures(held - self.mana_pool.treasure)
        return True

    def _sacrifice_treasures(self, n: int):
        """Treasure mana was just spent: sacrifice that many of the Treasures
        the pool counted (match_runner._turn_pool marks them). A token leaves
        the game, it does not go to the graveyard."""
        for token in [c for c in self.zones.battlefield
                      if getattr(c, "_in_pool", False)][:n]:
            self.zones.battlefield.remove(token)
            self.permanent_left()
            self._log("  Treasure sacrificed for mana")

    def tap_lands(self):
        """
        Tap untapped lands for mana, then tap mana dorks.

        Respects gs.mana_reserve: if > 0, leave that many lands physically
        untapped so they're available for instant-speed plays during the
        opponent's response windows (_tap_for_response picks them up then).

        Priority for which lands stay untapped: tap single-color basics first
        (they're cheapest), keep dual-colored lands untapped last (most flexible
        for interaction mana). E.g. with reserve=1 and [Forest, Plains, Temple
        Garden]: tap Forest, tap Plains, leave Temple Garden untapped.
        """
        from engine.keywords import KWTag
        reserve = getattr(self, 'mana_reserve', 0)
        untapped = [l for l in self.zones.lands_on_battlefield()
                    if not l.tapped and l.name.lower() not in FETCH_LANDS]   # a held fetch stays untapped

        if reserve <= 0:
            for land in untapped:
                land.tapped = True
                self.mana_pool.add_land(land.type_line, land.name, land.oracle_text or "")
        else:
            # Sort: basics (single-type) first, duals/flex last
            def _tap_priority(land):
                t = land.type_line.lower()
                colors = sum(1 for w in ('plains','island','swamp','mountain','forest')
                             if w in t)
                return colors  # 1=basic (tap first), 2=dual (hold last)

            ordered = sorted(untapped, key=_tap_priority)
            n_tap = max(0, len(ordered) - reserve)
            for land in ordered[:n_tap]:
                land.tapped = True
                self.mana_pool.add_land(land.type_line, land.name, land.oracle_text or "")
            if len(ordered) > n_tap:
                held = [l.name for l in ordered[n_tap:]]
                self._log(f"  tap_lands: held {held} untapped (reserve={reserve})")

        # Tap mana dorks — creatures that produce mana each turn
        for card in self.zones.battlefield:
            if card.is_land():
                continue
            if not card.has(Tag.CREATURE):
                continue
            if getattr(card, 'tapped', False):
                continue
            if getattr(card, 'summoning_sickness', False) and KWTag.HASTE not in card.tags:
                continue
            if KWTag.MANA_DORK not in card.tags:
                continue
            # Determine mana color from oracle text or type line
            oracle = (getattr(card, 'oracle_text', '') or '').lower()
            color = 'G'   # default: green (most dorks)
            if 'add {w}' in oracle:  color = 'W'
            elif 'add {u}' in oracle: color = 'U'
            elif 'add {b}' in oracle: color = 'B'
            elif 'add {r}' in oracle: color = 'R'
            elif 'add {g}' in oracle: color = 'G'
            elif 'add one mana' in oracle or 'add {c}' in oracle:
                self.mana_pool.flex += 1
                card.tapped = True
                self._log(f"  {card.name}: tap for C mana")
                continue
            card.tapped = True
            self.mana_pool.add(color, 1)
            self._log(f"  {card.name}: tap for {{{color}}}")

            # Gran-Gran trigger: "Whenever Gran-Gran becomes tapped, draw a card,
            # then discard a card." This fires on ANY tap, including for mana.
            if card.name == "Gran-Gran":
                if self.zones.library:
                    self.zones.hand.append(self.zones.library.pop(0))
                if self.zones.hand:
                    # Discard worst card (excess land or lowest-cmc spell)
                    worst = min(self.zones.hand,
                                key=lambda c: (1 if c.is_land() else 2,
                                               -getattr(c, 'cmc', 0)))
                    self.zones.hand.remove(worst)
                    self.zones.graveyard.append(worst)
                    self._log(f"  Gran-Gran tap trigger: draw 1, discard {worst.name}")
                    # Monument to Endurance trigger: whenever you discard, choose one
                    # that hasn't been chosen this turn:
                    #   A) Draw a card   B) Create Treasure   C) Each opponent loses 3 life
                    # Optimal sequence: drain first (life loss = primary win condition),
                    # then draw (card advantage), then treasure (extra mana).
                    monument_up = any(c.name == "Monument to Endurance"
                                      for c in self.zones.battlefield)
                    if monument_up:
                        monument_choices = getattr(self, '_monument_choices_this_turn', set())
                        if 'drain' not in monument_choices:
                            # Drain 3 life from all opponents
                            if hasattr(self, '_match_opp') and self._match_opp:
                                self._match_opp.life -= 3
                                self._log(f"  Monument to Endurance: opponent loses 3 life "
                                          f"(now at {self._match_opp.life})")
                            monument_choices.add('drain')
                        elif 'draw' not in monument_choices:
                            # Draw a card (card advantage)
                            if self.zones.library:
                                self.zones.hand.append(self.zones.library.pop(0))
                                self._log("  Monument to Endurance: draw a card")
                            monument_choices.add('draw')
                        else:
                            # Create a Treasure token
                            self.mana_pool.flex += 1
                            self._log("  Monument to Endurance: create Treasure")
                        self._monument_choices_this_turn = monument_choices

    # -------------------------------------------------------------------
    # Land classification helpers (Phase 0B)
    # -------------------------------------------------------------------

    # Fetch lands: sacrifice → search library for a land → put into play
    FETCH_LANDS = FETCH_LANDS      # engine.mana: one list, also what never taps for mana

    # Fetch lands that sacrifice without paying life
    FREE_FETCHES = {"fabled passage", "escape tunnel", "evolving wilds",
                    "terramorphic expanse"}
    # "...put it onto the battlefield tapped": the fetched land gives no mana
    # this turn. (Fabled Passage untaps it at four or more lands; see
    # _fetched_enters_tapped.)
    TAPPED_FETCHES = {"escape tunnel", "evolving wilds", "terramorphic expanse"}

    # Fetch land → which basic land types it can find
    FETCH_TARGETS = {
        "flooded strand":    {"plains", "island"},
        "polluted delta":    {"island", "swamp"},
        "bloodstained mire": {"swamp", "mountain"},
        "windswept heath":   {"forest", "plains"},
        "wooded foothills":  {"mountain", "forest"},
        "scalding tarn":     {"island", "mountain"},
        "misty rainforest":  {"forest", "island"},
        "verdant catacombs": {"swamp", "forest"},
        "arid mesa":         {"mountain", "plains"},
        "marsh flats":       {"plains", "swamp"},
        "prismatic vista":   None,   # any basic
        "fabled passage":    None,   # any basic
        "escape tunnel":     None,
        "evolving wilds":    None,
        "terramorphic expanse": None,
    }

    # Shock lands: pay 2 life or enter tapped
    SHOCK_LANDS = {
        "hallowed fountain", "watery grave", "blood crypt",
        "stomping ground", "temple garden", "steam vents",
        "overgrown tomb", "sacred foundry", "breeding pool",
        "godless shrine",
    }

    # Lands that always enter tapped
    TAPLANDS = {
        "temple of silence", "temple of deceit", "temple of malice",
        "temple of abandon", "temple of plenty", "temple of mystery",
        "temple of triumph", "temple of enlightenment", "temple of epiphany",
        "temple of malady",
        # Gain lands
        "scoured barrens", "tranquil cove", "bloodfell caves",
        "rugged highlands", "blossoming sands", "dismal backwater",
        "swiftwater cliffs", "jungle hollow", "wind-scarred crag",
        "thornwood falls",
        # Bridges
        "razortide bridge", "mistvault bridge", "drossforge bridge",
        "slagwoods bridge", "thornglint bridge", "goldmire bridge",
        "silverbluff bridge", "tanglepool bridge", "rustvale bridge",
        "darkmoss bridge",
    }

    # Fast lands: enter untapped if you control ≤2 other lands
    FAST_LANDS = {
        "seachrome coast", "darkslick shores", "blackcleave cliffs",
        "copperline gorge", "razorverge thicket", "spirebluff canal",
        "blooming marsh", "concealed courtyard", "inspiring vantage",
        "botanical sanctum",
        # SOS Standard fast lands
        # Stormcarved Coast was listed here, but it is a slow land (tapped
        # unless you control two or more OTHER lands), the opposite of a fast
        # land. Its own text decides now (_enters_tapped_by_text).
    }

    def _is_fetch_land(self, card: Card) -> bool:
        return card.name.lower() in self.FETCH_LANDS

    def _enters_tapped(self, card: Card) -> bool:
        """Determine if a land enters the battlefield tapped."""
        name = card.name.lower()

        # Always-tapped lands
        if name in self.TAPLANDS:
            return True

        # Elegant Parlor — always enters tapped (surveil land)
        if name == "elegant parlor":
            return True

        # Shock lands: in goldfish, always pay 2 life (perfect player wants speed)
        if name in self.SHOCK_LANDS:
            return False  # pay 2 life, enter untapped

        # Fast lands: untapped if ≤2 other lands
        if name in self.FAST_LANDS:
            other_lands = self.zones.count_lands_in_play() - 1  # exclude self
            return other_lands > 2

        # Arena of Glory: enters tapped unless you control a Mountain
        if name == "arena of glory":
            has_mountain = any("mountain" in c.type_line.lower()
                              for c in self.zones.lands_on_battlefield())
            return not has_mountain

        # Dalkovan Encampment: enters tapped unless you control a Swamp or Mountain
        if name == "dalkovan encampment":
            has_swamp_or_mountain = any(
                "swamp" in c.type_line.lower() or "mountain" in c.type_line.lower()
                for c in self.zones.lands_on_battlefield())
            return not has_swamp_or_mountain

        # Fabled Passage: tapped if <4 lands
        if name == "fabled passage":
            return self.zones.count_lands_in_play() < 4

        return self._enters_tapped_by_text(card)

    def _enters_tapped_by_text(self, card: Card) -> bool:
        """Read "enters tapped" off the card instead of a name list.

        The name lists above cover about 60 lands; 47 more in decks/ (surveil
        lands, Triomes, creature lands, bounce lands, Bojuka Bog...) always
        enter tapped and were being tapped for mana the turn they were played.
        # ponytail: conditions it does not recognise count as untapped (the
        # old behaviour), e.g. Starting Town's turn count.
        """
        import re
        name = (card.name or "").lower()
        text = re.sub(r"\([^)]*\)", "", (card.oracle_text or "").lower())
        text = text.replace(name, "this land").replace("enters the battlefield tapped", "enters tapped")
        lands = [c for c in self.zones.lands_on_battlefield() if c is not card]

        def controls(kind):                       # "a swamp", "a basic land"
            word = kind.strip().removeprefix("an ").removeprefix("a ").split()[0]
            for c in lands:
                # "Basic Land - Swamp": supertypes before the dash, subtypes after
                supers, _, subs = (c.type_line or "").lower().replace("\u2014", "-").partition("-")
                if word in (supers.split() if word == "basic" else subs.split()):
                    return True
            return False

        for sentence in re.split(r"[.\n]", text):
            sentence = sentence.strip()
            if sentence == "this land enters tapped":
                return True
            m = re.fullmatch(r"this land enters tapped unless you control (.+)", sentence)
            if m:
                cond = m.group(1)
                if cond == "two or more other lands":
                    return len(lands) < 2
                if cond.startswith(("a ", "an ")):
                    return not any(controls(k) for k in cond.split(" or "))
                return False
            if sentence == "if you control two or more other lands, this land enters tapped":
                return len(lands) >= 2
        return False

    def revolt_active(self) -> bool:
        """Revolt: has a permanent left the battlefield under this player's
        control this turn? A per-player flag, cleared in the cleanup step.

        Set today by: a fetch land sacrificed, a creature dead in combat
        (match loop), permanent_left(). NOT set by tokens leaving, exile,
        bounce, or the many handlers that move cards themselves -- so this
        can say no when the answer is yes, never the other way (there is no
        central leave-the-battlefield hook)."""
        return self.revolt_this_turn

    def permanent_left(self):
        """Call when a permanent leaves the battlefield under this player's control."""
        self.revolt_this_turn = True

    def crack_fetch(self, card: Card, need_mana_now: bool = True) -> bool:
        """Activate a fetch land that was played with hold_fetch=True: any time
        the pilot has priority, on either player's turn. The land it finds is
        a landfall event of its own. False (nothing happens) if the card is
        not a fetch on the battlefield, it is tapped (every fetch costs {T}),
        or the life cannot be paid. need_mana_now only steers which land is
        found and whether a shock land is paid for or enters tapped."""
        if (card not in self.zones.battlefield or not self._is_fetch_land(card)
                or card.tapped):
            return False
        pays_life = card.name.lower() not in self.FREE_FETCHES
        if pays_life and self.life < 1:
            return False                    # cannot pay the life
        if not self._resolve_fetch(card, need_mana_now=need_mana_now):
            # Nothing left to find: the cost is still paid and the land is
            # still sacrificed. (play_land's automatic crack does not do this:
            # nobody cracks a fetch into an empty library by choice.)
            leave_battlefield(self, card)
            if pays_life:
                self.life -= 1
            self.zones.shuffle()
            self._log(f"  Fetch: {card.name} found nothing (life={self.life})")
        return True

    def escape_tunnel_targets(self) -> list:
        """Legal targets for Escape Tunnel's second ability among my creatures:
        "target creature with power 2 or less"."""
        from engine.match_state import safe_power
        return [c for c in self.zones.battlefield
                if c.has(Tag.CREATURE) and safe_power(c) <= 2]

    def escape_tunnel_unblockable(self, tunnel: Card, creature: Card) -> bool:
        """Escape Tunnel's second ability: "{T}, Sacrifice this land: Target
        creature with power 2 or less can't be blocked this turn." The land
        must have been played with hold_fetch=True. False (nothing happens) if
        the Tunnel is not untapped on the battlefield or the creature is not
        a legal target."""
        if (tunnel.name != "Escape Tunnel" or tunnel.tapped
                or tunnel not in self.zones.battlefield
                or creature not in self.escape_tunnel_targets()):
            return False
        leave_battlefield(self, tunnel)
        if KWTag.UNBLOCKABLE not in creature.tags:
            creature.tags.add(KWTag.UNBLOCKABLE)
            creature._unblockable_until_eot = True      # _cleanup_step takes it off
        self._log(f"  Escape Tunnel: {creature.name} can't be blocked this turn")
        return True

    _TYPE_COLOUR = {"plains": "W", "island": "U", "swamp": "B", "mountain": "R", "forest": "G"}

    def _land_colors(self, land) -> set:
        """Colours a land can make: its basic land types plus any 'Add {X}' in its text."""
        import re
        t = (land.type_line or "").lower()
        cols = {c for k, c in self._TYPE_COLOUR.items() if k in t}
        for part in re.findall(r"add ([^.\n]*)", (land.oracle_text or "").lower()):
            cols |= {x.upper() for x in re.findall(r"\{([wubrg])\}", part)}
        return cols

    def _colors_wanted(self) -> set:
        """Colours in the mana costs of the spells still in hand and library."""
        import re
        cols = set()
        for c in list(self.zones.hand) + list(self.zones.library):
            if not c.is_land():
                cols |= set(re.findall(r"[WUBRG]", c.mana_cost or ""))
        return cols

    def _one_more_mana_matters(self, land: Card) -> bool:
        """Would the mana from `land` (being played now) let us cast more this turn?
        Counts the pool plus the untapped lands already in play, then asks whether the
        cards in hand can use one more than that. The old test compared each card with
        pool + 1 before the lands were tapped, so only one-drops counted: a deck holding
        an Ephemerate paid 2 life for every shock land, and a deck holding only a
        three-drop on turn three was told it did not need the mana.
        ponytail: lands that tap for two count as one; X spells count as their base cost."""
        have = self.mana_pool.total() + sum(
            1 for c in self.zones.battlefield
            if c.is_land() and c is not land and not getattr(c, "tapped", False)
            and not self._is_fetch_land(c))
        used = 0
        for cost in sorted(int(getattr(c, "cmc", 0) or 0) for c in self.zones.hand if not c.is_land()):
            if cost and used + cost <= have + 1:
                used += cost
        return used > have

    def _resolve_fetch(self, card: Card, need_mana_now: bool = True) -> bool:
        """
        Resolve a fetch land: sacrifice it, search library for a matching
        land, put that land onto the battlefield.

        Smart target selection (perfect player):
        - If need_mana_now: prefer untapped lands (basic > shock > skip tapped)
        - If !need_mana_now: prefer free tapped lands (surveil > basic > shock)
        - Always prefer basic over shock (save life)
        - Fetch pays 1 life (from oracle text)
        """
        name = card.name.lower()
        targets = self.FETCH_TARGETS.get(name)

        # Find ALL matching lands in library
        candidates = []
        for lib_card in self.zones.library:
            if not lib_card.is_land():
                continue
            t = lib_card.type_line.lower()
            if targets is None:
                if "basic" in t:
                    candidates.append(lib_card)
            else:
                for basic_type in targets:
                    if basic_type in t:
                        candidates.append(lib_card)
                        break

        if not candidates:
            return False

        # Colours the deck's spells need that our lands cannot make yet. A fetch used to
        # take a basic every time ("save life"): Marsh Flats found Plains, then Swamp, and
        # a hand of blue cards sat there for eight turns.
        missing = self._colors_wanted() - set().union(
            *[self._land_colors(l) for l in self.zones.battlefield if l.is_land()] or [set()])

        # Rank candidates by preference
        def fetch_priority(c):
            return (-len(self._land_colors(c) & missing),) + _by_speed_and_life(c)

        def _by_speed_and_life(c):
            n = c.name.lower()
            enters_tapped = self._enters_tapped(c)
            is_basic = "basic" in c.type_line.lower()
            is_shock = n in self.SHOCK_LANDS

            if need_mana_now:
                # Want untapped: basic (0 life) > shock (2 life) > tapped (no mana)
                if is_basic:       return (0, 0)   # free, untapped
                if is_shock:       return (0, 2)   # untapped but costs life
                if not enters_tapped: return (0, 1) # other untapped
                return (1, 0)                       # tapped = last resort
            else:
                # Don't need mana: tapped dual (free) > basic > shock
                if enters_tapped and not is_basic:
                    return (0, 0)  # Elegant Parlor etc — free dual, enters tapped (fine)
                if is_basic:       return (1, 0)
                if is_shock:       return (2, 2)   # avoid paying life when we don't need mana
                return (1, 1)

        best = min(candidates, key=fetch_priority)

        # Sacrifice the fetch (already on battlefield from play_land)
        leave_battlefield(self, card)

        # Fetch costs 1 life (oracle: "pay 1 life, sacrifice"). Fabled Passage
        # is "{T}, Sacrifice" with no life payment.
        if name not in self.FREE_FETCHES:
            self.life -= 1

        # Put found land onto battlefield from library
        self.zones.library.remove(best)
        self.zones.battlefield.append(best)
        best.turn_entered = self.turn

        # The fetched land entering is its own landfall event (second of the
        # two a fetch generates; the fetchland ETB fired in play_land).
        from engine.card_effects import on_landfall
        on_landfall(self)

        # Shock land: pay 2 life for untapped
        if best.name.lower() in self.SHOCK_LANDS:
            if need_mana_now and self.life > self.SHOCK_LIFE_FLOOR:
                self.life -= 2
                self._log(f"  Shock: {best.name} (pay 2 life, life={self.life})")
            else:
                # Don't need mana — let it enter tapped, save 2 life
                best.tapped = True
                self._log(f"  Fetch → {best.name} (tapped, saved 2 life)")
                self.zones.shuffle()
                return True

        enters_tapped = self._enters_tapped(best) or self._fetched_enters_tapped(name)
        if not enters_tapped:
            best.tapped = True
            self.mana_pool.add_land(best.type_line, best.name, best.oracle_text or "")
        else:
            best.tapped = True

        self.zones.shuffle()
        self._log(f"  Fetch: {card.name} → {best.name}"
                  f"{' (tapped)' if enters_tapped else ''}"
                  f" (life={self.life})")
        return True

    def _fetched_enters_tapped(self, fetch_name: str) -> bool:
        """Does the land this fetch found enter tapped? Called after the fetch
        is in the graveyard and the found land is on the battlefield."""
        if fetch_name in self.TAPPED_FETCHES:
            return True
        if fetch_name == "fabled passage":
            # "...tapped... Then if you control four or more lands, untap that land."
            return self.zones.count_lands_in_play() < 4
        return False

    def _best_fetch_target(self):
        """A land to search up with a "search for a land card" effect: prefer a
        basic (it taps for mana once untapped), else any land, in library
        order. Deterministic."""
        lands = [c for c in self.zones.library if c.is_land()]
        if not lands:
            return None
        basics = [c for c in lands if "basic" in (c.type_line or "").lower()]
        return basics[0] if basics else lands[0]

    def fetch_lands_to_battlefield(self, count: int) -> int:
        """Search the library for up to `count` land cards, put them onto the
        battlefield TAPPED, then shuffle -- the real effect of Primeval Titan
        and Scapeshift (was a `mana_pool.flex += count` proxy, #231/#239).

        A tapped land makes no mana this turn, as the oracle text says -- UNLESS
        an Amulet of Vigor is out, which untaps each one, so the fetch is real
        burst mana only in that combo. Fires landfall per land. Returns how many
        lands were put in."""
        from engine.card_effects import on_landfall
        amulet = getattr(self, "_amulet_of_vigor_active", False)
        put = 0
        for _ in range(max(0, count)):
            land = self._best_fetch_target()
            if land is None:
                break
            self.zones.library.remove(land)
            self.zones.battlefield.append(land)
            land.turn_entered = self.turn
            land.tapped = True
            on_landfall(self)
            if amulet:                      # untaps the tapped land -> mana this turn
                land.tapped = False
                self.mana_pool.add_land(land.type_line, land.name, land.oracle_text or "")
            put += 1
        if put:
            self.zones.shuffle()
        return put

    @staticmethod
    def has_land_face(card: Card) -> bool:
        """A spell with a land on its back (Witch Enchanter // Witch-Blessed Meadow)."""
        bf = getattr(card, "back_face", None)
        return bool(bf) and not card.is_land() and "Land" in (bf.get("type_line") or "")

    def play_land_face(self, card: Card) -> bool:
        """Play a modal double-faced card from hand as the land on its back. It uses the
        land drop and the card is that land from here on.
        ponytail: it always enters tapped. Most of these let you pay 3 life to have it
        untapped; add that choice if a tapped land is costing tempo."""
        if not self.has_land_face(card) or card not in self.zones.hand or not self.can_play_land():
            return False
        bf = card.back_face
        front = card.name
        card.name = bf.get("name", card.name)
        card.type_line = bf.get("type_line", card.type_line)
        card.oracle_text = bf.get("oracle_text", "") or ""
        card.mana_cost, card.cmc = "", 0
        card.power = card.toughness = None
        card.tags.clear()
        card._auto_tag()
        self.zones.play_from_hand(card)
        card.tapped = True
        card.turn_entered = self.turn
        self.lands_played_this_turn += 1
        self._log(f"  Land: {card.name} (the back of {front}, enters tapped)")
        from engine.card_effects import on_landfall
        on_landfall(self)
        return True

    def play_land(self, card: Card, hold_fetch: bool = False) -> bool:
        """Play a land. A fetch land is cracked at once unless `hold_fetch`:
        then it stays on the battlefield, untapped and making no mana, until
        the pilot calls crack_fetch() (#171)."""
        if card not in self.playable_lands():
            return False
        if card in self.zones.hand:
            self.zones.play_from_hand(card)
        else:                                   # from the graveyard
            self.zones.graveyard.remove(card)
            self.zones.battlefield.append(card)
            card.tapped = False
        self.lands_played_this_turn += 1
        card.turn_entered = self.turn

        # Fetch lands: sacrifice and search
        if self._is_fetch_land(card):
            # The fetchland's own ETB is a landfall event (603.6c), and the
            # land it fetches is a second landfall event (fired inside
            # _resolve_fetch). Real fetches therefore trigger landfall TWICE
            # in one turn -- the line Reckless Pyrosurfer's battle cry relies
            # on. Previously the fetch path returned before on_landfall, so
            # fetches produced ZERO landfall triggers (latent bug).
            from engine.card_effects import on_landfall
            on_landfall(self)
            if hold_fetch:
                card.tapped = False
                self._log(f"  Land: {card.name} (held)")
                return True
            # Do we need mana from this fetch? Check if we have castable spells
            self._resolve_fetch(card, need_mana_now=self._one_more_mana_matters(card))
            return True

        # Shock lands: pay 2 life in goldfish (perfect player wants speed)
        if card.name.lower() in self.SHOCK_LANDS:
            if self.life <= self.SHOCK_LIFE_FLOOR:
                # At low life the land enters tapped: a pilot was paying 2 life at 3.
                card.tapped = True
                self._log(f"  Land: {card.name} (enters tapped, life {self.life})")
                return True
            if getattr(self, "_match_opp", None) is not None and not self._one_more_mana_matters(card):
                # In a match life is a resource: no use for the mana this turn, no payment.
                card.tapped = True
                self._log(f"  Land: {card.name} (enters tapped, mana not needed)")
                return True
            self.life -= 2
            self._log(f"  Shock: {card.name} (pay 2 life, life={self.life})")

        # Check if land enters tapped
        if self._enters_tapped(card):
            card.tapped = True  # enters tapped, no mana this turn
            self._log(f"  Land: {card.name} (enters tapped, "
                      f"{self.zones.count_lands_in_play()} total)")
        else:
            card.tapped = True  # tap immediately for mana
            self.mana_pool.add_land(card.type_line, card.name, card.oracle_text or "")
            self._log(f"  Land: {card.name} "
                      f"({self.zones.count_lands_in_play()} total)")

        # Landfall — any card on battlefield whose trigger fires on a
        # land ETB (rule 603.6c). Fires once per land drop.
        from engine.card_effects import on_landfall
        on_landfall(self)
        return True

    def cast_spell(self, card: Card) -> bool:
        from engine.keywords import KWTag
        if card not in self.zones.hand or card.is_land():
            return False
        # Effective cost after any per-card reductions ('this spell
        # costs {X} less' — Hearth Elemental, Eddymurk Crab, etc.)
        if not self.can_cast(card):
            return False
        # ── High Noon lock (symmetric: both players limited to 1 spell/turn) ──
        # 'Each player can't cast more than one spell each turn.'
        # Check before paying mana so the cast is properly blocked.
        opp = getattr(self, '_match_opp', None)
        high_noon_in_play = (
            any(c.name == "High Noon" for c in self.zones.battlefield)
            or (opp is not None
                and any(c.name == "High Noon" for c in opp.zones.battlefield))
        )
        if high_noon_in_play and self.spells_cast_this_turn >= 1:
            self._log(f"  [High Noon lock] {card.name} blocked (1 spell/turn limit)")
            return False
        # ── Voice of Victory lock: opp's Voice blocks our casts on their turn ──
        # 'Your opponents can't cast spells during your turn.'
        # If opp controls Voice and this is a reactive window (we're casting
        # during their turn), block. Active player's main phase casts are
        # unaffected (their _is_reactive_cast flag is False/unset).
        if (opp is not None
                and getattr(self, '_is_reactive_cast', False)
                and any(c.name == "Voice of Victory" for c in opp.zones.battlefield)):
            self._log(f"  [Voice of Victory lock] {card.name} blocked (opp's turn)")
            return False
        self._with_own_discount(card, self.pay_mana)
        self.spells_cast_this_turn += 1
        self.last_cast_countered = False
        # Cosmogrand Zenith — 'Whenever you cast your second spell
        # each turn, create two 1/1 white Human Soldier tokens OR
        # put a +1/+1 counter on each creature you control.' Fires
        # ON the second spell's cast (before it resolves).
        if self.spells_cast_this_turn == 2:
            from engine.card_effects import on_cosmogrand_second_spell
            on_cosmogrand_second_spell(self)
        # ── R1 priority-stack path (opt-in; defaults OFF). Parallel to legacy. ──
        # When an opted-in APL (caster's OR opponent's) declares
        # WANTS_PRIORITY_STACK, route this cast through the real on-stack LIFO
        # priority loop instead of the legacy synchronous window below. With the
        # gate OFF (every non-opted-in deck) this whole block is skipped: no
        # calls, no imports, no random() -> the legacy path is bit-identical.
        _skip_legacy_window = False
        if (_priority_stack_enabled(self)
                and not getattr(self, '_in_counter_window', False)):
            from engine.priority_stack import run_priority_stack
            result = run_priority_stack(self, card)      # 'countered' | 'resolved'
            if result == 'countered':
                self.last_cast_countered = True
                # graveyard move + SBA already done inside run_priority_stack.
                return True
            _skip_legacy_window = True                    # opp already had the window

        # ── Counter window: opponent gets one chance to counter ──
        # Skip if we're already inside a counter window (no counter-
        # the-counter chains in this approximation), or if the spell
        # itself is a counterspell (countering counters is allowed but
        # would need stack semantics we don't model).
        if not _skip_legacy_window and not getattr(self, '_in_counter_window', False):
            opp_apl = getattr(self, '_match_opp_apl', None)
            opp_gs  = getattr(self, '_match_opp', None)
            if opp_apl is not None and opp_gs is not None:
                self._in_counter_window = True
                try:
                    from engine.counter_resolver import try_counter_spell
                    countered = try_counter_spell(opp_apl, opp_gs, self, card)
                finally:
                    self._in_counter_window = False
                if countered:
                    self.last_cast_countered = True
                    # Spell cost was paid but the spell does nothing.
                    # Move to graveyard, skip resolution. It has to leave the
                    # hand too: it used to stay there as well, so a countered
                    # spell could simply be cast again and one card sat in two
                    # zones (the source of "list.remove(x): x not in list").
                    if card in self.zones.hand:
                        self.zones.hand.remove(card)
                    self.zones.graveyard.append(card)
                    # It was still cast: prowess and other "whenever you cast
                    # a noncreature spell" counts must see it.
                    if not card.has(Tag.CREATURE):
                        self.noncreature_spells_this_turn += 1
                    self._log(f"  [COUNTERED] {card.name}")
                    self.check_state_based_actions()
                    return True
        if card.has(Tag.INSTANT) or card.has(Tag.SORCERY):
            self.zones.cast_to_graveyard(card)
            self.noncreature_spells_this_turn += 1
            # Per-card spell resolve (Abandon Attachments etc.) +
            # Class on-cast triggers (Artist's Talent, Stormchaser's).
            from engine.card_effects import on_spell_resolve
            from engine.classes import class_on_spell_cast
            if card.name not in self.resolved_by_pilot:
                on_spell_resolve(self, card)
            class_on_spell_cast(card, self)
        else:
            self.zones.play_from_hand(card)
            card.turn_entered = self.turn
            if card.has(Tag.CREATURE) and KWTag.HASTE not in card.tags:
                card.summoning_sickness = True
            else:
                # Noncreature permanent (enchantment, artifact, planeswalker)
                if not card.has(Tag.CREATURE):
                    self.noncreature_spells_this_turn += 1
            # Kumano Faces Kakkazan chapter II: the next creature spell
            # this turn enters with an extra +1/+1 counter. Consume the
            # flag when a creature actually lands.
            if (card.has(Tag.CREATURE)
                    and getattr(self, "_pending_kumano_bonus", False)):
                card.counters += 1
                self._pending_kumano_bonus = False
                self._log(f"    Kumano II bonus: +1/+1 on {card.name}")
            self._fire_etb_triggers(card)
        self._log(f"  Cast: {card.name} (CMC {card.cmc:.0f}, pool left: {self.mana_pool.total()})")
        # Spider Manifestation: 'Whenever you cast a spell with MV 4+, untap this creature.'
        if card.cmc >= 4:
            for c in self.zones.battlefield:
                if c.name == "Spider Manifestation" and getattr(c, 'tapped', False):
                    c.tapped = False
                    self._log(f"  Spider Manifestation: untap (MV {card.cmc:.0f} spell cast)")
        self.check_state_based_actions()
        return True

    def put_via_vial(self, card: Card, vial: Card) -> bool:
        from engine.keywords import KWTag
        if card not in self.zones.hand or not card.has(Tag.CREATURE):
            return False
        if vial not in self.zones.battlefield or vial.name != "Aether Vial":
            return False
        if int(vial.counters) != int(card.cmc):
            return False
        self.zones.play_from_hand(card)
        card.turn_entered = self.turn
        if KWTag.HASTE not in card.tags:
            card.summoning_sickness = True
        self._fire_etb_triggers(card)
        self._log(f"  Vial ({vial.counters}): {card.name}")
        self.check_state_based_actions()
        return True

    def put_into_play(self, card: Card, from_zone: str = "hand") -> bool:
        """Put a card onto the battlefield AND fire its ETB triggers.

        Use this from APL cheat paths (Primeval Titan fetches,
        reanimation, Through the Breach, Whir of Invention, etc.)
        instead of a raw `gs.zones.battlefield.append(card)` — the
        raw append skips ETB dispatch, so generic ETB_EFFECTS handlers
        never fire for cards cheated in that way.

        from_zone: 'hand' | 'graveyard' | 'library' | 'exile' |
                   None (already removed from all zones by caller).
        Returns True if the card was put into play.
        """
        from engine.keywords import KWTag

        if from_zone == "hand" and card in self.zones.hand:
            self.zones.hand.remove(card)
        elif from_zone == "graveyard" and card in self.zones.graveyard:
            self.zones.graveyard.remove(card)
        elif from_zone == "library" and card in self.zones.library:
            self.zones.library.remove(card)
        # from_zone=None → caller already handled zone removal.

        self.zones.battlefield.append(card)
        card.turn_entered = self.turn
        if card.has(Tag.CREATURE) and KWTag.HASTE not in card.tags:
            card.summoning_sickness = True
        self._fire_etb_triggers(card)
        return True

    def transform(self, card: Card) -> bool:
        """Transform a DFC permanent to its back face (Stage 2 of the
        T1.3+T1.4 transform arc).

        Per CR 701.32: turn the permanent over so its other face is up.
        The permanent retains its onboard counters, attached cards, and
        tap state. Per CR 302.1 summoning sickness is NOT reset by
        transform -- the permanent remains under its controller's
        continuous control through the flip, so a Saga that has been
        in play multiple turns becomes a back-face creature that CAN
        attack the same turn it transforms (Avatar Roku attacks T6 when
        Roku ticks chapter III on T6 upkeep).

        We model the flip by mutating the Card in place:
          - name / type_line / oracle_text / power / toughness update
            to back-face values
          - loyalty updates only if back face is a planeswalker
          - tags are cleared and re-derived from new type_line
          - is_transformed flips True (one-way; we don't model
            day/night-style flip-back yet)
          - .counters (+1/+1) is PRESERVED per CR 701.32
          - .lore_counters resets to 0 (saga is gone; back-face
            creature doesn't carry lore counters)
          - summoning_sickness left untouched per CR 302.1

        Returns True on successful transform; False if the card has no
        back_face populated (single-face card or pre-Stage-1 data)."""
        if not card.back_face:
            self._log(f"  WARN: tried to transform {card.name} "
                      f"but no back_face populated")
            return False
        bf = card.back_face
        card.is_transformed = True
        card.name = bf.get("name", card.name)
        card.type_line = bf.get("type_line", card.type_line)
        card.oracle_text = bf.get("oracle_text", "") or ""
        card.power = bf.get("power")
        card.toughness = bf.get("toughness")
        # Loyalty: only set if back face is a planeswalker. Creature
        # back faces (Avatar Roku, Etching of Kumano) have loyalty=None
        # in card_db; skip the update so card.loyalty stays at front-
        # face value (0 for non-PW front faces).
        bf_loyalty = bf.get("loyalty")
        if bf_loyalty is not None:
            try:
                card.loyalty = int(bf_loyalty)
            except (TypeError, ValueError):
                pass
        # Reset lore counters -- saga is gone.
        card.lore_counters = 0
        # Re-derive tags from new type_line (Saga -> Creature etc.)
        card.tags.clear()
        card._auto_tag()
        self._log(f"  TRANSFORMED: {card.name} ({card.type_line})")
        return True

    def vial_in_play(self):
        for c in self.zones.battlefield:
            if c.name == "Aether Vial":
                return c
        return None

    def castable_via_vial(self) -> list:
        vial = self.vial_in_play()
        if not vial:
            return []
        return [c for c in self.zones.hand
                if c.has(Tag.CREATURE) and int(c.cmc) == int(vial.counters)]


    # -----------------------------------------------------------------------
    # ETB trigger system
    # -----------------------------------------------------------------------

    def _fire_etb_triggers(self, entered: Card, _depth: int = 0):
        """Fire ETB triggers. _depth prevents infinite recursion from clones."""
        if _depth > 2:
            return
        self._apply_existing_board_etb(entered)
        self._apply_entering_etb(entered, _depth=_depth)
        self._apply_static_abilities()

    def _apply_existing_board_etb(self, entered: Card):
        """Existing permanents react to something new entering."""
        if not entered.has(Tag.CREATURE):
            return
        is_human = "human" in entered.type_line.lower()
        for perm in self.zones.battlefield:
            if perm is entered:
                continue
            # Champion of the Parish: +1/+1 when a Human enters
            if perm.name == "Champion of the Parish" and is_human:
                perm.counters += 1
                self._log(f"    Champion: +1 → {perm.effective_power()}/{perm.effective_toughness()}")
            # Thalia's Lieutenant: +1/+1 when any Human enters (her static trigger)
            if perm.name == "Thalia's Lieutenant" and is_human:
                perm.counters += 1
                self._log(f"    Lieutenant: +1 → {perm.effective_power()}/{perm.effective_toughness()}")
            # Guide of Souls: whenever ANOTHER creature enters, gain 1 life + 1 energy
            if perm.name == "Guide of Souls":
                self.life   += 1
                self.energy += 1
                self._log(f"    Guide of Souls: creature entered → +1 life ({self.life}), +1 energy ({self.energy})")
            # Enduring Innocence: 'Whenever one or more other creatures
            # you control with power 2 or less enter, draw a card.
            # This ability triggers only once each turn.'
            if (perm.name == "Enduring Innocence"
                    and not self.innocence_drew_this_turn
                    and entered.effective_power() <= 2):
                self.zones.draw(1)
                self.innocence_drew_this_turn = True
                self._log("    Enduring Innocence: small creature ETB → draw 1")

    def _apply_entering_etb(self, entered: Card, _depth: int = 0):
        """The entering card fires its own ETB effects."""
        from engine.sagas import is_saga, tick_saga
        from engine.classes import is_class, class_etb
        from engine.card_effects import on_etb
        n = entered.name
        bf = self.zones.battlefield

        # Sagas enter with one lore counter and immediately fire their
        # chapter I ability. The counter is modeled via card.counters
        # (0 → 1 on ETB), with subsequent upkeep ticks advancing it.
        if is_saga(entered):
            tick_saga(entered, self)
            # Saga chapter I may reference the battlefield state — fall
            # through so other static abilities still apply.

        # Class enchantments enter at level 1 and run their ETB ability.
        if is_class(entered):
            class_etb(entered, self)

        # Per-card ETB dispatch (covers unique cards without hard-coded
        # branches in game_state).
        if n not in self.resolved_by_pilot:
            on_etb(self, entered)

        # Phantasmal Image: copy the highest-power creature in play
        if n == "Phantasmal Image":
            targets = [c for c in bf if c is not entered and c.has(Tag.CREATURE)]
            if targets:
                best = max(targets, key=lambda c: (c.effective_power(), c.cmc))
                entered.copying    = best.name
                entered.type_line  = best.type_line
                entered.oracle_text= best.oracle_text
                entered.power      = best.power
                entered.toughness  = best.toughness
                entered.colors     = list(best.colors)
                entered.tags       = set(best.tags)
                entered.counters   = best.counters
                self._log(f"    Image copies {best.name} "
                          f"({best.effective_power()}/{best.effective_toughness()})")
                self._fire_etb_triggers(entered, _depth=_depth + 1)

        # Thalia's Lieutenant: +1/+1 to all other Humans; +1/+1 per other Human
        elif n == "Thalia's Lieutenant":
            human_count = 0
            for perm in bf:
                if perm is entered:
                    continue
                if perm.has(Tag.CREATURE) and "human" in perm.type_line.lower():
                    perm.counters += 1
                    human_count   += 1
            entered.counters += human_count
            if human_count:
                self._log(f"    Lieutenant ETB: +1/+1 to {human_count} Humans, "
                          f"self {entered.effective_power()}/{entered.effective_toughness()}")

        # Urdnan, Dromoka Warrior: ETB puts +1/+1 counter on target creature
        # Target the biggest creature on board for maximum value
        elif n == "Urdnan, Dromoka Warrior":
            targets = [c for c in bf if c is not entered and c.has(Tag.CREATURE)]
            if targets:
                best = max(targets, key=lambda c: c.effective_power())
                best.counters += 1
                self._log(f"    Urdnan ETB: +1/+1 on {best.name} "
                          f"→ {best.effective_power()}/{best.effective_toughness()}")

# ---------------------------------------------------------------------------
# GameResult — output of one goldfish game, returned by BaseAPL.run_game()
# ---------------------------------------------------------------------------

from dataclasses import dataclass, field as dc_field

@dataclass
class GameResult:
    won:          bool       = False
    kill_turn:    int        = 0
    turn_count:   int        = 0
    mulligans:    int        = 0
    opening_hand: list       = dc_field(default_factory=list)
    lands_played: list       = dc_field(default_factory=list)
    spells_cast:  list       = dc_field(default_factory=list)
    turn_snapshots: list     = dc_field(default_factory=list)  # per-turn board state dicts
