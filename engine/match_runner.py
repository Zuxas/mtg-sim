"""
engine/match_runner.py — Both-sides simulation framework

Runs two APLs against each other in a real game, not a goldfish race.
Both players draw cards, play lands, cast creatures, attack and block.

This is what enables real matchup data — both decks executing their
actual game plan simultaneously, with real combat and interaction.

Architecture:
  - Player A (us): runs our APL as normal
  - Player B (opponent): runs their APL (GenericAPL, AutoAPL, or hand-tuned)
  - Each turn: both players take actions in phase order
  - Combat: Player A attacks → Player B blocks (or vice versa)
  - Win condition: deal 20 damage to opponent, or opponent has 0 life

The result feeds into the meta-analyzer DB as real matchup data.

Usage:
    from engine.match_runner import run_match, run_match_set
    result = run_match(our_apl, our_deck, their_apl, their_deck, on_play=True)
    results = run_match_set(our_apl, our_deck, their_apl, their_deck, n=1000)
"""

from __future__ import annotations
import contextlib
import random
import concurrent.futures
from dataclasses import dataclass, field
from typing import Optional
from engine.game_state import GameState, Phase
from engine.zones import dies
from engine.zones import Zones
from engine.mana import ManaPool
from data.card import Card, Tag
from engine.match_state import MatchSetResults

import copy as _copy


def _copy_card(card):
    """Per-game copy of a card: the card plus its own lists/sets/dicts.

    Same isolation between games as deepcopy for the flat attributes a Card
    has, at a fraction of the cost (#137). test_card_copy_isolation.py fails
    if a Card ever grows a nested mutable attribute (front_face / back_face
    are shared: they are read-only Scryfall face data).
    """
    new = _copy.copy(card)
    for k, v in vars(card).items():
        if isinstance(v, (list, set, dict)):
            setattr(new, k, _copy.copy(v))
    return new



@dataclass
class MatchResult:
    won:           bool  = False
    kill_turn:     int   = 0
    loser_life:    int   = 20
    winner_damage: int   = 0
    mulligans_a:   int   = 0
    mulligans_b:   int   = 0
    turn_count:    int   = 0
    tie:           bool  = False   # timed out dead even; winner was a coin flip (#29)
    snapshots_a:   list  = field(default_factory=list)


class TwoPlayerGameState:
    """
    Minimal game state for both-sides simulation.
    Each player has their own hand, battlefield, graveyard, mana.
    """
    def __init__(self, deck_a: list, deck_b: list,
                 on_play: bool = True, seed: int = None):
        self.rng = random.Random(seed)
        self.turn     = 0
        self.on_play  = on_play   # True = player A is on the play

        # Player A state
        self.hand_a   = []
        self.bf_a     = []   # battlefield
        self.gy_a     = []   # graveyard
        self.life_a   = 20
        self.mana_a   = 0
        self.land_played_a = False
        self.lands_played_a = 0   # land plays used this turn
        self.revolt_a = False      # a permanent of theirs left the battlefield this turn
        self.damage_to_b = 0   # damage A has dealt to B
        self.noncreature_spells_a = 0  # noncreature spells cast this turn by A
        self.spells_cast_a = 0  # total spells cast this turn by A (High Noon lock)

        # Player B state
        self.hand_b   = []
        self.bf_b     = []
        self.gy_b     = []
        self.life_b   = 20
        self.mana_b   = 0
        self.land_played_b = False
        self.lands_played_b = 0   # land plays used this turn
        self.revolt_b = False      # a permanent of theirs left the battlefield this turn
        self.damage_to_a = 0   # damage B has dealt to A
        self.noncreature_spells_b = 0  # noncreature spells cast this turn by B
        self.spells_cast_b = 0  # total spells cast this turn by B (High Noon lock)

        # R4: persistent per-player exile lists. The match path otherwise has
        # NO durable exile (each _build_view creates a fresh GameState whose
        # zones.exile is a throwaway list), so a warp creature exiled at end
        # step would vanish and could never be recast. These lists hold the
        # warp-exiled (and, when the gate is on, any view-exiled) cards across
        # turns so cast_spell_from_warp_exile can find them. They are ONLY
        # touched behind _warp_match_gate -> when the gate is OFF they stay
        # empty and unused, and the match path is byte-identical.
        self.exile_a = []
        self.exile_b = []

        # Deep-copy decks to isolate per-game Card state.
        # Pre-fix: shallow `list(deck)` shared Card refs across games,
        # so mutations (summoning_sickness, lore_counters, is_transformed,
        # +1/+1 counters, tap state) leaked between games and inflated
        # win rates by ~3-5pp on aggressive matchups (BE vs Domain Zoo
        # measured 98.5% pre-fix vs ~94% post-fix at n=200 seed=42).
        # Partial fix: APL instance state ALSO leaks; full determinism
        # requires Stage 1.6 fresh-session work. Surfaced 2026-04-26 by
        # Stage 1 perf validation; see
        # harness/knowledge/tech/perf-within-matchup-parallelism-2026-04-26.md
        self.lib_a = [_copy_card(c) for c in deck_a]
        self.lib_b = [_copy_card(c) for c in deck_b]
        self.rng.shuffle(self.lib_a)
        self.rng.shuffle(self.lib_b)

    def draw_a(self, n=1) -> list:
        drawn = []
        for _ in range(n):
            if self.lib_a:
                drawn.append(self.lib_a.pop(0))
        self.hand_a.extend(drawn)
        return drawn

    def draw_b(self, n=1) -> list:
        drawn = []
        for _ in range(n):
            if self.lib_b:
                drawn.append(self.lib_b.pop(0))
        self.hand_b.extend(drawn)
        return drawn

    def lands_in_play_a(self) -> int:
        return sum(1 for c in self.bf_a if c.is_land())

    def lands_in_play_b(self) -> int:
        return sum(1 for c in self.bf_b if c.is_land())

    def power_a(self) -> int:
        return sum(_safe_power(c) for c in self.bf_a
                   if not c.is_land() and not getattr(c,'summoning_sickness',True))

    def power_b(self) -> int:
        return sum(_safe_power(c) for c in self.bf_b
                   if not c.is_land() and not getattr(c,'summoning_sickness',True))

    def _tick_warp_player(self, player: str) -> None:
        """R4 match-path end-step warp tick for ONE player (the active player
        whose end step it is). Mirrors GameState._tick_warp (game_state.py
        L757) but operates on this player's flat battlefield (bf_a/bf_b) and
        persistent exile list (exile_a/exile_b) instead of a single-player
        view's zones, because the match has two states.

        Scans the active player's battlefield for creatures cast via Warp
        (card._warp_cast), moves each to that player's exile, clears
        _warp_cast so it does not re-fire, and sets the cast-from-exile
        markers (_warp_recastable + _warp_exiled_turn = current turn) read by
        cast_spell_from_warp_exile on a LATER turn.

        Called ONLY behind _warp_match_gate -> never runs when the gate is OFF,
        so the match end-step path is byte-identical for non-opted-in decks."""
        if player == "a":
            bf, ex = self.bf_a, self.exile_a
        else:
            bf, ex = self.bf_b, self.exile_b
        for c in list(bf):
            if getattr(c, "_warp_cast", False):
                bf.remove(c)
                ex.append(c)
                c._warp_cast = False
                c._warp_recastable = True
                c._warp_exiled_turn = self.turn


def _land_pool(battlefield):
    """Fresh ManaPool with one mana per land (color-aware via add_land)."""
    pool = ManaPool()
    for c in battlefield:
        if c.is_land():
            try:
                pool.add_land(c.type_line or "", c.name or "")
            except Exception:
                pool.add("C", 1)
    return pool


def _turn_pool(gs, player: str, untap: bool = False):
    """Mana pool the ACTIVE player carries through their own turn (#24).

    Built from lands in play at the start of their main phase 1 (`untap=True`),
    then shared by their combat-window and main-2 views, so mana spent in main 1
    is gone in main 2. Lands played later add their own mana via
    GameState.play_land. cost_reduction is per-view scratch state, so it resets.

    This is a budget of mana sources, not a rules mana pool: leftover ritual
    mana carries to the next phase, which CR 500.4 would not allow.

    Reactive views (the non-active player's counterspell, combat-trick and
    end-step windows) do NOT use this. They still get _land_pool(), a full
    pool, as before. Making them use what the player left over needs APLs that
    hold mana back, and in this runner they cannot: views are pre-filled, so
    reserve_mana()/tap_lands() have nothing to withhold. With leftovers only,
    UW Control cast 0 counters in 60 games. That half of #24 needs real
    tapped/untapped land state first.
    """
    attr = "pool_" + player
    pool = getattr(gs, attr, None)
    if untap or pool is None:
        bf = gs.bf_a if player == "a" else gs.bf_b
        pool = _land_pool(bf)
        # Treasures are mana the player can spend this turn (#185). They go in
        # their own bucket, spent after everything else; GameState.pay_mana
        # sacrifices a marked token each time that bucket is drawn on, so an
        # unneeded Treasure is still there next turn.
        for c in bf:
            if c.name == "Treasure Token":
                c._in_pool = True
                pool.treasure += 1
        setattr(gs, attr, pool)
    pool.cost_reduction = 0
    return pool


class _PhaseView(GameState):
    """Per-phase GameState view that can log changes to life / damage_dealt.

    Opponent life loss reaches a view on two channels: handlers that write
    `_match_opp.life`, and APL/handler code that only bumps `damage_dealt`
    (about 150 sites). The shared burn primitives write BOTH for one event.
    Logging each write in order lets _sync_view tell those apart (#23).
    """
    def _logged(attr, kind):
        key = "_pv_" + attr

        def _get(self):
            return self.__dict__.get(key, 0)

        def _set(self, value):
            old = self.__dict__.get(key)
            self.__dict__[key] = value
            log = self.__dict__.get("_log_" + kind)   # one list per channel
            if log is not None and old is not None and value != old:
                log.append((kind, old - value if kind == "life" else value - old))
        return property(_get, _set)

    life = _logged("life", "life")
    damage_dealt = _logged("damage_dealt", "dmg")
    del _logged


def _watch(view, opp_view) -> list:
    """Start logging `view`'s damage_dealt bumps and `opp_view`'s life changes
    into one ordered list. Call after both views are seeded."""
    log = []
    view.__dict__["_log_dmg"] = log
    opp_view.__dict__["_log_life"] = log
    return log


def _sync_view(gs, player: str, view, log: list):
    """Write a phase view's life and damage back to the match state (#23).

    `view` belongs to `player`; its life is copied straight back (fetch/shock
    payments, lifegain). The opponent loses the sum of the logged events, where
    a damage_dealt bump and an equal life write next to each other are ONE
    event written to both channels. Negative life entries are lifegain.
    # ponytail: adjacency test. Miscounts only if two separate sources of the
    # same size hit back to back on different channels. Goes away once every
    # handler writes life only.
    """
    loss, i = 0, 0
    while i < len(log):
        kind, n = log[i]
        if n > 0 and i + 1 < len(log) and log[i + 1] == ("life" if kind == "dmg" else "dmg", n):
            i += 1
        loss += n
        i += 1
    if player == "a":
        gs.life_a = view.life
        gs.life_b -= loss
        gs.damage_to_b += max(loss, 0)
    else:
        gs.life_b = view.life
        gs.life_a -= loss
        gs.damage_to_a += max(loss, 0)


def _check_dead(gs, result, turn_num: int) -> bool:
    """State-based check on BOTH players (CR 704.5a). Fills `result` and
    returns True if the game is over. Called after every phase that can change
    life, so a dead player takes no further actions and a player who pays
    their last life on their own turn loses."""
    a_dead, b_dead = gs.life_a <= 0, gs.life_b <= 0
    if not (a_dead or b_dead):
        return False
    if a_dead and b_dead:
        # Simultaneous: a draw by the rules. No consumer models draws yet, so
        # it is a seeded coin flip, flagged as a tie.
        result.won = gs.rng.random() < 0.5
        result.tie = True
    else:
        result.won = b_dead
    result.kill_turn = result.turn_count = turn_num
    result.loser_life = gs.life_b if result.won else gs.life_a
    result.winner_damage = gs.damage_to_b if result.won else gs.damage_to_a
    return True


def _simple_play_turn(gs: TwoPlayerGameState, player: str, apl=None):
    """
    Turn simulator for a player.

    If `apl` is provided, build a single-player `GameState` view over
    TwoPlayerGameState's per-player fields and delegate the precombat
    turn to `apl.main_phase(view)` + `apl.main_phase2(view)` if it
    exists. Zone lists are aliased between view and TwoPlayerGameState,
    so mutations (casts, plays, triggers) propagate.

    If `apl` is None (or the APL path raises an unhandled exception
    without SIM_DEBUG set), fall through to the legacy heuristic:
    play one land + cheapest-CMC nonland spells from hand. The legacy
    heuristic ignores APL entirely and is only here as a safety net;
    it was the sole code path from this file's creation until the
    APL wiring landed 2026-04-24 (see
    harness/knowledge/tech/match-runner-bug-2026-04-23.md).
    """
    if apl is not None:
        import os, sys
        from engine.game_state import GameState
        from apl.match_apl import MatchAPL, RemovalAwareGoldfishAdapter

        def _build_view(for_player):
            """Construct a single-player GameState aliasing the
            appropriate per-player fields of the shared TwoPlayerGameState."""
            if for_player == "a":
                on_play = gs.on_play
                hand, bf, gy, lib = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a
                life, land_played = gs.life_a, gs.lands_played_a
            else:
                on_play = not gs.on_play
                hand, bf, gy, lib = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b
                life, land_played = gs.life_b, gs.lands_played_b
            v = _PhaseView(mainboard=[], on_play=on_play)
            v.turn              = gs.turn
            v.zones.hand        = hand   # list aliased — mutations propagate
            v.zones.battlefield = bf
            v.zones.graveyard   = gy
            v.zones.library     = lib
            v.life              = life
            v.lands_played_this_turn = land_played
            v.revolt_this_turn = getattr(gs, 'revolt_' + for_player)
            # R4 (gated): alias this player's PERSISTENT exile so warp-exiled
            # cards survive across turns/views and cast_spell_from_warp_exile
            # can find them (it requires `card in self.zones.exile`). Gate OFF
            # -> exile stays the fresh throwaway list and this view is
            # byte-identical to the trilogy baseline.
            if _warp_match_gate(gs):
                v.zones.exile = gs.exile_a if for_player == "a" else gs.exile_b
            # Sync spell counters from TwoPlayerGameState (High Noon needs this
            # to persist across main_phase / main_phase2 / end_step view recreations)
            if for_player == "a":
                v.spells_cast_this_turn        = gs.spells_cast_a
                v.noncreature_spells_this_turn = gs.noncreature_spells_a
            else:
                v.spells_cast_this_turn        = gs.spells_cast_b
                v.noncreature_spells_this_turn = gs.noncreature_spells_b
            # Color-aware mana via ManaPool.add_land -- handles basics,
            # duals, fetchlands (flex), Wasteland (colorless), etc.
            # Active player: the pool they carry through this turn (#24).
            # Opponent: a full pool, as before (see _turn_pool).
            v.mana_pool = (_turn_pool(gs, for_player, untap=True) if for_player == player
                           else _land_pool(bf))
            return v

        view     = _build_view(player)
        opp      = "b" if player == "a" else "a"
        opp_view = _build_view(opp)
        # Wire opponent reference so cast_spell can check High Noon on opp's bf
        view._match_opp = opp_view
        # Wire opp's APL ref so cast_spell can ask them about counterspells
        view._match_opp_apl = gs.apl_b if player == "a" else gs.apl_a
        opp_view._match_opp_apl = gs.apl_a if player == "a" else gs.apl_b
        opp_view._match_opp = view

        # Auto-upgrade goldfish APLs to opp-aware removal play.
        # Hand-tuned MatchAPLs (BorosEnergyMatchAPL etc.) keep their own logic.
        match_apl = apl if isinstance(apl, MatchAPL) else RemovalAwareGoldfishAdapter(apl)
        loss_log = _watch(view, opp_view)

        # Start of turn, once per player turn, before the first main phase
        # (#184). GameState runs this in its own turn loop; the match loop
        # never did, so Sagas did not advance, Aether Vial got no counters,
        # Delver never flipped and Dragon's Rage Channeler never reached
        # delirium. _upkeep_step() leaves out the goldfish Treasure shortcut.
        phase = view.phase
        try:
            view._upkeep_step()
        except Exception as e:
            if os.environ.get("SIM_DEBUG"):
                raise
            print(f"  [WARN upkeep failed player={player} turn={gs.turn}: {e}]", file=sys.stderr)
        view.phase = phase

        try:
            match_apl.main_phase_match(view, opp_view)
        except Exception as e:
            if os.environ.get("SIM_DEBUG"):
                raise
            print(
                f"  [WARN _simple_play_turn APL exec failed for "
                f"{type(apl).__name__} player={player} turn={gs.turn}: {e}]",
                file=sys.stderr,
            )

        # Sync back — APL may have played a land this turn; also sync spell counts
        if player == "a":
            gs.land_played_a = view.land_played
            gs.lands_played_a = view.lands_played_this_turn
            gs.revolt_a = view.revolt_this_turn
            gs.noncreature_spells_a = getattr(view, 'noncreature_spells_this_turn', 0)
            gs.spells_cast_a = getattr(view, 'spells_cast_this_turn', 0)
        else:
            gs.land_played_b = view.land_played
            gs.lands_played_b = view.lands_played_this_turn
            gs.revolt_b = view.revolt_this_turn
            gs.noncreature_spells_b = getattr(view, 'noncreature_spells_this_turn', 0)
            gs.spells_cast_b = getattr(view, 'spells_cast_this_turn', 0)
        # Life and damage back to the match state (#23). The view is fresh, so
        # view.damage_dealt holds only this main phase's damage. This replaces
        # the old WANTS_STORM-only damage sync.
        _sync_view(gs, player, view, loss_log)
        return

    # -------- Legacy heuristic fallback (apl is None) --------
    if player == "a":
        hand    = gs.hand_a
        bf      = gs.bf_a
        gy      = gs.gy_a
        mana    = gs.lands_in_play_a()
        land_ok = not gs.land_played_a
    else:
        hand    = gs.hand_b
        bf      = gs.bf_b
        gy      = gs.gy_b
        mana    = gs.lands_in_play_b()
        land_ok = not gs.land_played_b

    # Play a land if possible
    lands_in_hand = [c for c in hand if c.is_land()]
    if land_ok and lands_in_hand:
        land = lands_in_hand[0]
        hand.remove(land)
        bf.append(land)
        mana += 1
        if player == "a":
            gs.land_played_a = True
            gs.lands_played_a = 1
        else:
            gs.land_played_b = True
            gs.lands_played_b = 1

    # Play creatures by CMC order
    mana_left = mana
    changed   = True
    while changed:
        changed = False
        playable = [c for c in hand
                    if not c.is_land()
                    and hasattr(c, 'cmc')
                    and c.cmc <= mana_left
                    and c.cmc > 0]
        if not playable:
            break
        # Prefer lowest CMC first (aggressive sequencing)
        card = min(playable, key=lambda c: c.cmc)
        hand.remove(card)
        card.summoning_sickness = True
        bf.append(card)
        mana_left -= card.cmc
        changed = True

    # Update mana available
    if player == "a":
        gs.mana_a = mana_left
    else:
        gs.mana_b = mana_left


def _run_player_turn(gs: TwoPlayerGameState, player: str, apl,
                     skip_draw: bool, result: MatchResult, turn_num: int) -> bool:
    """Run one player's turn: draw, main, combat, main2, win check.

    Phase 4 of match-runner combat-gap fix (2026-04-26 evening / 2026-04-27).
    Extracted from run_match's inline turn handling so the loop can respect
    on_play: first-player goes first per turn (with T1 draw skip), second-
    player goes second (always draws).

    Pre-Phase-4: A always acted first per loop iteration, AND B always drew
    on T1, regardless of on_play. Both bugs compounded into a structural
    ~6pp player-A advantage in mirror matches (BE mirror n=1000: 57.4% A
    wins; Murktide mirror: 55.6%). Phase 4 makes turn order honor on_play.

    Returns True if the game ended this turn (caller should return result).
    """
    # Phase 3.5 Stage B: clear tapped_from_attack at start of player's
    # turn (creature untap step). Vigilance creatures don't tap to
    # attack, so this only clears non-vigilance creatures.
    own_bf = gs.bf_a if player == "a" else gs.bf_b
    for c in own_bf:
        c.tapped_from_attack = False
        # Untap step (#134): a creature a handler tapped (Eddymurk Crab's
        # ETB, a mana creature) untaps here. Pilots read `tapped` when they
        # choose attackers and blockers.
        # ponytail: creatures only. Untapping lands too moves 15 decks'
        # passive kill turn by 1-2.5 turns; that is its own change.
        if not c.is_land():
            c.tapped = False
        # Reset until-end-of-turn battle-cry grants (Reckless Pyrosurfer
        # landfall instances) accumulated last turn -- mirrors
        # GameState.run_turn (game_state.py ~289). on_landfall re-accumulates
        # this turn's instances during main phase 1 (_simple_play_turn) below,
        # and _resolve_combat consumes them.
        if getattr(c, "_battle_cry_instances", 0):
            c._battle_cry_instances = 0

    # Azure Beastbinder strip wears off "until your next turn".
    # On the attacker's next untap, restore stashed tags + P/T on
    # any opp permanents we previously stripped.
    opp_bf = gs.bf_b if player == "a" else gs.bf_a
    for c in opp_bf:
        if getattr(c, '_abilities_stripped', False):
            stashed = getattr(c, '_beastbind_stashed_tags', None)
            if stashed is not None:
                c.tags = set(stashed)
                c._beastbind_stashed_tags = None
            orig_p = getattr(c, '_beastbind_orig_power', None)
            orig_t = getattr(c, '_beastbind_orig_toughness', None)
            if orig_p is not None:
                c.power = orig_p
                c.toughness = orig_t
                c._beastbind_orig_power = None
                c._beastbind_orig_toughness = None
            c._abilities_stripped = False

    # Reset spell counts for this player's new turn (High Noon + Slickshot tracking)
    if player == "a":
        gs.noncreature_spells_a = 0
        gs.spells_cast_a = 0
    else:
        gs.noncreature_spells_b = 0
        gs.spells_cast_b = 0

    # Draw step
    if not skip_draw:
        if not (gs.lib_a if player == "a" else gs.lib_b):
            # Rule 104.3c: drawing from an empty library loses the game.
            # ponytail: draw step only; spell and ability draws from an
            # empty library are still no-ops (draw_a/draw_b and handlers).
            result.won           = player != "a"
            result.kill_turn     = turn_num
            result.turn_count    = turn_num
            result.loser_life    = gs.life_a if player == "a" else gs.life_b
            result.winner_damage = gs.damage_to_a if player == "a" else gs.damage_to_b
            return True
        if player == "a":
            gs.draw_a(1)
        else:
            gs.draw_b(1)

    # Main phase 1
    _simple_play_turn(gs, player, apl)
    if _check_dead(gs, result, turn_num):
        return True

    # R5: planeswalker loyalty activation (gated; once per player-turn so the
    # CR 606.3 budget holds by construction). Gate OFF -> no-op, byte-identical.
    _run_pw_activations(gs, player, apl)
    if _check_dead(gs, result, turn_num):
        return True

    # Combat (Phase 3: keyword-aware -- first strike, deathtouch,
    # lifelink, trample, flying-vs-blocker, indestructible.
    # Phase 3.5 Stage B: 5-tuple return adds defender_lifelink_gain.)
    dmg, attacker_lost, defender_lost, lifelink_gain, defender_lifelink_gain, creatures_hit = _resolve_combat(gs, player)
    if lifelink_gain > 0 and apl is not None:
        apl._gained_life_this_turn = True   # see MatchAPL.own_end_step
    if player == "a":
        gs.damage_to_b += dmg
        gs.life_b      -= dmg
        gs.life_a      += lifelink_gain
        gs.life_b      += defender_lifelink_gain
        for c in attacker_lost: dies(gs.bf_a, gs.gy_a, c); gs.revolt_a = True
        for c in defender_lost:
            if c in gs.bf_b: dies(gs.bf_b, gs.gy_b, c)
            gs.revolt_b = True
    else:
        gs.damage_to_a += dmg
        gs.life_a      -= dmg
        gs.life_b      += lifelink_gain
        gs.life_a      += defender_lifelink_gain
        for c in attacker_lost:
            if c in gs.bf_b: dies(gs.bf_b, gs.gy_b, c)
            gs.revolt_b = True
        for c in defender_lost:
            if c in gs.bf_a: dies(gs.bf_a, gs.gy_a, c)
            gs.revolt_a = True

    # Cecil Darkness drawback (2026-05-08 audit fix):
    # "Whenever Cecil deals damage, you lose that much life."
    # Approximation: if Cecil attacked AND survived (not in attacker_lost),
    # he likely dealt damage. Lose life equal to Cecil's power (default 2).
    # This makes Cecil a real tempo trade vs free deathtouch.
    attacker_bf = gs.bf_a if player == "a" else gs.bf_b
    cecil_in_attacker = any(c.name == "Cecil, Dark Knight" for c in attacker_bf)
    cecil_died = any(c.name == "Cecil, Dark Knight" for c in attacker_lost)
    if cecil_in_attacker and not cecil_died and creatures_hit > 0:
        cecils_alive = sum(1 for c in attacker_bf if c.name == "Cecil, Dark Knight")
        cecil_dmg = 2 * cecils_alive  # Cecil's base power = 2
        if player == "a":
            gs.life_a -= cecil_dmg
        else:
            gs.life_b -= cecil_dmg

    # Enduring Curiosity: each one draws a card per creature that dealt combat
    # damage to a player (as a creature or once it is back as an enchantment).
    if creatures_hit > 0:
        atk_bf = gs.bf_a if player == "a" else gs.bf_b
        draws = creatures_hit * sum(c.name == "Enduring Curiosity" for c in atk_bf)
        if draws:
            (gs.draw_a if player == "a" else gs.draw_b)(draws)

    if _check_dead(gs, result, turn_num):
        return True

    # Main phase 2 (Phase 1 wiring, commit a31f360)
    _run_post_combat_phase(gs, player, apl)

    return _check_dead(gs, result, turn_num)


def _run_post_combat_phase(gs: TwoPlayerGameState, player: str, apl):
    """Phase 1 of match-runner combat-gap fix (2026-04-26 morning).

    Calls apl.main_phase2(view) after _resolve_combat resolves, so
    BE's main_phase2 work fires in match mode (Phlage hardcast/escape,
    Pyromancer ETB+GY, Lightning Bolt face burn, Ocelot end-step Cat
    tokens, Bombardment lethal sac, Ajani transform check, saga casts,
    face_burn role iteration).

    Pre-fix: match-runner only called main_phase_match; main_phase2
    was never invoked. Diagnostic B 2026-04-26 surfaced this gap.
    See harness/knowledge/tech/match-runner-combat-gap-2026-04-26.md.

    Caveats (Phase 2 fixes):
    - view.energy resets to 0 each phase call. Pre-existing energy
      from main_phase is lost. APL flags persist on apl instance.
    - APLs without main_phase2 method no-op via getattr fallback.
    """
    if apl is None:
        return
    import os, sys
    from engine.game_state import GameState
    from apl.match_apl import MatchAPL, RemovalAwareGoldfishAdapter

    if player == "a":
        on_play = gs.on_play
        hand, bf, gy, lib = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a
        life, land_played = gs.life_a, gs.lands_played_a
        prev_damage = gs.damage_to_b
    else:
        on_play = not gs.on_play
        hand, bf, gy, lib = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b
        life, land_played = gs.life_b, gs.lands_played_b
        prev_damage = gs.damage_to_a

    view = _PhaseView(mainboard=[], on_play=on_play)
    view.turn              = gs.turn
    view.zones.hand        = hand
    view.zones.battlefield = bf
    view.zones.graveyard   = gy
    view.zones.library     = lib
    view.life              = life
    view.lands_played_this_turn = land_played
    view.revolt_this_turn = getattr(gs, 'revolt_' + player)
    view.damage_dealt      = prev_damage
    # Sync spell counters (High Noon needs persistence across views)
    if player == "a":
        view.spells_cast_this_turn        = gs.spells_cast_a
        view.noncreature_spells_this_turn = gs.noncreature_spells_a
    else:
        view.spells_cast_this_turn        = gs.spells_cast_b
        view.noncreature_spells_this_turn = gs.noncreature_spells_b

    view.mana_pool = _turn_pool(gs, player)  # what main 1 left over (#24)

    if player == "a":
        opp_hand, opp_bf, opp_gy = gs.hand_b, gs.bf_b, gs.gy_b
        opp_life = gs.life_b
    else:
        opp_hand, opp_bf, opp_gy = gs.hand_a, gs.bf_a, gs.gy_a
        opp_life = gs.life_a
    opp_view = _PhaseView(mainboard=[], on_play=not on_play)
    opp_view.turn = gs.turn
    opp_view.zones.hand = opp_hand
    opp_view.zones.battlefield = opp_bf
    opp_view.zones.graveyard = opp_gy
    opp_view.life = opp_life
    view._match_opp = opp_view  # for High Noon check (looks at opp's battlefield)
    view._match_opp_apl = gs.apl_b if player == "a" else gs.apl_a
    opp_view._match_opp_apl = gs.apl_a if player == "a" else gs.apl_b
    opp_view._match_opp = view

    match_apl = apl if isinstance(apl, MatchAPL) else RemovalAwareGoldfishAdapter(apl)
    loss_log = _watch(view, opp_view)

    try:
        if hasattr(match_apl, 'main_phase2_match'):
            match_apl.main_phase2_match(view, opp_view)
        elif hasattr(match_apl, 'main_phase2'):
            match_apl.main_phase2(view)
        # Beginning of the active player's end step. Runs here because this
        # is the last point with the active player's view built and synced.
        # ponytail: fires before the turn's win check, not after; fine while
        # own_end_step only makes tokens/gains life, move if it deals damage.
        own_end = getattr(match_apl, 'own_end_step', None)
        if own_end:
            own_end(view, opp_view)
    except Exception as e:
        if os.environ.get("SIM_DEBUG"):
            raise
        print(
            f"  [WARN _run_post_combat_phase APL exec failed for "
            f"{type(apl).__name__} player={player} turn={gs.turn}: {e}]",
            file=sys.stderr,
        )

    _sync_view(gs, player, view, loss_log)
    if player == "a":
        gs.spells_cast_a = getattr(view, 'spells_cast_this_turn', gs.spells_cast_a)
        gs.noncreature_spells_a = getattr(view, 'noncreature_spells_this_turn', gs.noncreature_spells_a)
    else:
        gs.spells_cast_b = getattr(view, 'spells_cast_this_turn', gs.spells_cast_b)
        gs.noncreature_spells_b = getattr(view, 'noncreature_spells_this_turn', gs.noncreature_spells_b)


def _safe_power(card) -> int:
    """Safely get a card's power as int, handling '*' and None."""
    try:
        ep = getattr(card, 'effective_power', None)
        if callable(ep):
            return ep()
        p = card.power
        if p is None or p == '*':
            return 2   # default for dynamic power cards
        return int(p)
    except Exception:
        return 0


def _safe_toughness(card) -> int:
    try:
        et = getattr(card, 'effective_toughness', None)
        if callable(et):
            return et()
        t = card.toughness
        if t is None or t == '*':
            return 2
        return int(t)
    except Exception:
        return 1


def _can_fight(card) -> bool:
    """True for a permanent that can attack or block: a creature.

    Combat used to admit every nonland permanent, and _safe_power turns a
    missing power into 2, so Seam Rip, Amulet of Vigor and Stormchaser's
    Talent attacked and blocked as 2/2s (about a third of all attackers).
    """
    # Cast for its impending cost: not a creature until the time counters are
    # gone. GameState.cast_spell_impending strips the tag and marks the card;
    # the type line still says Creature, so check before reading it. Time
    # counters alone do not decide it: a suspend or vanishing creature has
    # them and fights.
    if getattr(card, "_impending_creature", False) and getattr(card, "time_counters", 0) > 0:
        return False
    types = (getattr(card, "type_line", "") or "").lower()
    # ponytail: Vehicles keep attacking uncrewed, as before; there is no crew
    # model. Add one, then drop the "vehicle" clause.
    return card.has(Tag.CREATURE) or "creature" in types or "vehicle" in types


def _can_block(card) -> bool:
    """_can_fight, minus permanents that are creatures only during their
    controller's turn (Kaito, Bane of Nightmares): blockers are declared on
    the opponent's turn, when such a card is not a creature (#140)."""
    return _can_fight(card) and not getattr(card, "_creature_on_own_turn_only", False)


def _legal_blockers(atk, blockers):
    """Filter blockers list to those legally able to block `atk` per
    evasion keywords. Returns a new list (does not mutate input).

    Phase 3.5 Stage A (2026-04-27): full block-eligibility coverage.
    Pre-Stage-A: only FLYING + REACH handled inline in _resolve_combat.

    Covers: UNBLOCKABLE, FLYING (vs reach), SHADOW (mutual restriction),
    HORSEMANSHIP, FEAR (artifact/black only), INTIMIDATE (artifact or
    shares-color). MENACE is handled at the assignment-count level in
    _resolve_combat, not here.
    """
    from engine.keywords import KWTag

    if KWTag.UNBLOCKABLE in atk.tags:
        return []

    legal = list(blockers)

    if KWTag.FLYING in atk.tags:
        legal = [b for b in legal
                 if KWTag.FLYING in b.tags or KWTag.REACH in b.tags]

    if KWTag.SHADOW in atk.tags:
        legal = [b for b in legal if KWTag.SHADOW in b.tags]
    else:
        legal = [b for b in legal if KWTag.SHADOW not in b.tags]

    if KWTag.HORSEMANSHIP in atk.tags:
        legal = [b for b in legal if KWTag.HORSEMANSHIP in b.tags]

    if KWTag.FEAR in atk.tags:
        legal = [b for b in legal
                 if 'Artifact' in (b.type_line or '')
                 or 'B' in (b.colors or [])]

    if KWTag.INTIMIDATE in atk.tags:
        atk_colors = set(atk.colors or [])
        legal = [b for b in legal
                 if 'Artifact' in (b.type_line or '')
                 or set(b.colors or []) & atk_colors]

    return legal


def _pw_match_gate(gs) -> bool:
    """R5 capability gate for the match path. Fires iff EITHER seat's APL opts
    in via WANTS_PW_LOYALTY. Reads the APLs stashed on the TwoPlayerGameState by
    run_match (gs.apl_a / gs.apl_b). The combo-sampler path never sets these, so
    getattr defaults keep it OFF there. Gate OFF -> every R5 branch below is
    skipped and the legacy combat/turn path is byte-identical."""
    return bool(getattr(getattr(gs, "apl_a", None), "WANTS_PW_LOYALTY", False)
                or getattr(getattr(gs, "apl_b", None), "WANTS_PW_LOYALTY", False))


def _warp_match_gate(gs) -> bool:
    """R4 capability gate for the match path. Fires iff EITHER seat's APL opts
    in via WANTS_WARP. Reads the APLs stashed on the TwoPlayerGameState by
    run_match (gs.apl_a / gs.apl_b), mirroring _pw_match_gate. The combo-sampler
    path never sets these, so getattr defaults keep it OFF there. Gate OFF ->
    the end-step warp tick is skipped and _build_view does NOT alias the
    persistent exile, so the match path is byte-identical to the trilogy
    baseline (the buggy-but-stable persist-forever path)."""
    return bool(getattr(getattr(gs, "apl_a", None), "WANTS_WARP", False)
                or getattr(getattr(gs, "apl_b", None), "WANTS_WARP", False))


def _storm_match_gate(gs) -> bool:
    """R3 capability gate (either-seat), for fidelity-wiring symmetry with
    _warp_match_gate. The actual main-phase-1 spell-damage sync in
    _simple_play_turn gates on the ACTIVE player's own WANTS_STORM (deliberate
    active-only choice -- so an opponent's main1 burn is NOT newly propagated
    inside a storm matchup; see spec 1.2). getattr-based, defaults False -> OFF
    for goldfish / combo-sampler paths that never set apl_a/apl_b."""
    return bool(getattr(getattr(gs, "apl_a", None), "WANTS_STORM", False)
                or getattr(getattr(gs, "apl_b", None), "WANTS_STORM", False))


# R6 hidden-information (card-advantage / inevitability) -- Increment 1 (scaffold + Phase 1
# timeout tiebreaker). Models card-advantage, NOT literal hidden info. Gate OFF -> legacy.
# Curated recurring-engine set (Increment-1; oracle "draw a card" fallback deferred to Phase 2).
_RECURRING_ENGINES = frozenset({
    "Monument to Endurance", "Artist's Talent", "Stormchaser's Talent",
    "Gran-Gran, Pacifist Pugilist",
})


def _hidden_info_match_gate(gs) -> bool:
    """R6 capability gate (either-seat), mirrors _warp/_storm_match_gate. getattr-based,
    defaults False -> OFF for goldfish / combo-sampler paths."""
    return bool(getattr(getattr(gs, "apl_a", None), "WANTS_HIDDEN_INFO", False)
                or getattr(getattr(gs, "apl_b", None), "WANTS_HIDDEN_INFO", False))


def _inevitability_score(life, hand, battlefield, opp_battlefield) -> float:
    """Zero-RNG card-advantage / inevitability score from counts only (R6). Higher = more
    likely to win the long game. recurring-engine count is load-bearing (a big hand can be
    dead cards -- raw hand size must NOT dominate). Weights are Increment-1 defaults; Phase 2
    calibrates them against a WR gate. Performs ZERO random() (keeps the gate-OFF NR clean)."""
    recurring = sum(1 for c in battlefield if getattr(c, "name", None) in _RECURRING_ENGINES)
    opp_power = sum(_safe_power(c) for c in opp_battlefield
                    if c.has(Tag.CREATURE) and not c.is_land())
    return 1.0 * life + 2.0 * len(hand) + 5.0 * recurring - 1.0 * opp_power


def _run_pw_activations(gs: TwoPlayerGameState, player: str, apl) -> int:
    """R5: gated planeswalker loyalty activation for the active player, called
    EXACTLY ONCE per player-turn (so CR 606.3 one-ability-per-PW-per-turn holds
    by construction -- no TwoPlayerGameState budget aliasing needed). Gate OFF ->
    returns 0 immediately, legacy turn path byte-identical.

    Builds a single-player GameState view aliasing the active player's zones
    (the same aliasing pattern _build_view uses), wires _self_apl so the chooser
    is reachable, sets each PW's starting loyalty at ETB when unset, and delegates
    the tick/budget/0-loyalty-SBA to planeswalkers.activate_pws_for_turn. Zero-RNG."""
    if not _pw_match_gate(gs):
        return 0
    from engine import planeswalkers as _pw
    from engine.game_state import GameState

    if player == "a":
        on_play = gs.on_play
        hand, bf, gy, lib, life = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a, gs.life_a
        opp_hand, opp_bf, opp_gy, opp_lib, opp_life = (
            gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b, gs.life_b)
    else:
        on_play = not gs.on_play
        hand, bf, gy, lib, life = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b, gs.life_b
        opp_hand, opp_bf, opp_gy, opp_lib, opp_life = (
            gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a, gs.life_a)

    pws = [c for c in bf
           if "planeswalker" in (getattr(c, "type_line", "") or "").lower()]
    if not pws:
        return 0

    # ETB-set-loyalty (gated): a freshly-deployed PW Card defaults to loyalty 0
    # (data.card) so the first +ability would trigger the 0-loyalty SBA on arrival.
    # Set the printed starting value when unset; never overwrite a live total.
    for c in pws:
        if not getattr(c, "loyalty", 0):
            start = _pw.PLANESWALKER_START_LOYALTY.get(c.name)
            if start:
                c.loyalty = start

    view = GameState(mainboard=[], on_play=on_play)
    view.turn            = gs.turn
    view.zones.hand      = hand   # aliased lists -> mutations propagate
    view.zones.battlefield = bf
    view.zones.graveyard = gy
    view.zones.library   = lib
    view.life            = life
    view._self_apl       = apl

    opp_view = GameState(mainboard=[], on_play=not on_play)
    opp_view.turn            = gs.turn
    opp_view.zones.hand      = opp_hand
    opp_view.zones.battlefield = opp_bf
    opp_view.zones.graveyard = opp_gy
    opp_view.zones.library   = opp_lib
    opp_view.life            = opp_life

    fired = _pw.activate_pws_for_turn(view, opp_view, apl)

    # Sync life back: + abilities can gain life (view.life) and ults can ping /
    # the opponent loses permanents (opp_view zones alias gs.bf, propagate free).
    if player == "a":
        gs.life_a, gs.life_b = view.life, opp_view.life
    else:
        gs.life_b, gs.life_a = view.life, opp_view.life
    return fired


# ---------------------------------------------------------------------------
# R2 instant-speed combat windows -- SECONDARY mirror (design 1.3).
#
# This is the sim-fallback path (Path B in design section 0); Murktide runs the
# bo3/match_engine path, NOT this one. The mirror exists for PATH PARITY so the
# gate behaves identically regardless of which runner a matchup takes. The whole
# block is reached ONLY when _instant_combat_enabled_runner is True, so the
# gate-OFF path is byte-identical to today's _resolve_combat.
# ---------------------------------------------------------------------------

def _instant_combat_enabled_runner(gs: "TwoPlayerGameState") -> bool:
    """R2 gate for the sim-fallback runner: True iff either seat opts in.

    Reads the APLs stashed on TwoPlayerGameState (gs.apl_a / gs.apl_b). Both
    lookups default to None/False, so the goldfish path -- which constructs
    TwoPlayerGameState WITHOUT apl_a/apl_b (run_goldfish at L1009) -- returns
    False and the gate-OFF combat path is untouched on every caller.
    """
    apl_a = getattr(gs, 'apl_a', None)
    apl_b = getattr(gs, 'apl_b', None)
    return bool(getattr(apl_a, 'WANTS_INSTANT_COMBAT', False)
                or getattr(apl_b, 'WANTS_INSTANT_COMBAT', False))


def _build_combat_view(gs: "TwoPlayerGameState", player: str, active: bool = False):
    """Build a single-player GameState view aliasing this seat's zone lists.

    Mirrors _simple_play_turn._build_view so mutations (removal moving a card
    bf -> gy, PUMP adding counters) propagate to the shared TwoPlayerGameState
    lists. Mana is filled color-aware from lands in play (same approximation the
    main-phase view uses)."""
    if player == "a":
        on_play = gs.on_play
        hand, bf, gy, lib = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a
        life = gs.life_a
    else:
        on_play = not gs.on_play
        hand, bf, gy, lib = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b
        life = gs.life_b
    v = _PhaseView(mainboard=[], on_play=on_play)
    v.turn = gs.turn
    v.zones.hand        = hand
    v.zones.battlefield = bf
    v.zones.graveyard   = gy
    v.zones.library     = lib
    v.life = life
    # Race state for the combat hooks (#134): damage this seat has dealt.
    v.damage_dealt = getattr(gs, "damage_to_b" if player == "a" else "damage_to_a", 0)
    v.mana_pool = _turn_pool(gs, player) if active else _land_pool(bf)
    return v


@contextlib.contextmanager
def _pilot_legality(gs: "TwoPlayerGameState", unready=()):
    """While a pilot picks attackers or blockers, show it the engine's
    combat legality (#134): a creature with haste is not summoning sick,
    and a creature that attacked last turn (tapped_from_attack) is tapped,
    as is every card in `unready` (creatures the engine will not let block).
    The pilot hooks read only `summoning_sickness` and `tapped`. Restored
    on exit."""
    from engine.keywords import KWTag
    unready = {id(c) for c in unready}
    saved = []
    for c in list(gs.bf_a) + list(gs.bf_b):
        if KWTag.HASTE in c.tags and getattr(c, 'summoning_sickness', False):
            saved.append((c, 'summoning_sickness', True))
            c.summoning_sickness = False
        if ((getattr(c, 'tapped_from_attack', False) or id(c) in unready)
                and not getattr(c, 'tapped', False)):
            saved.append((c, 'tapped', False))
            c.tapped = True
    try:
        yield
    finally:
        for c, attr, old in saved:
            setattr(c, attr, old)


def _unready(def_bf, blockers):
    """Defender's nonland permanents the engine will not let block (Kaito off
    its own turn, an impending Overlord, effect-tapped): shown to pilots as
    tapped so they plan around the real blockers (#134). Only cards that
    look like creatures: masking Talents or Monument moved pilot play
    outside combat."""
    ok = {id(b) for b in blockers}
    return [c for c in def_bf
            if not c.is_land() and id(c) not in ok
            and (c.has(Tag.CREATURE)
                 or "creature" in (getattr(c, "type_line", "") or "").lower())]


def _run_combat_window_runner(gs: "TwoPlayerGameState", attacker: str, window: int):
    """Run one gated combat window on the sim-fallback runner via the SHARED
    helper (engine.match_engine._run_combat_window). Returns nothing; mutations
    land on the aliased zone lists. ZERO random()."""
    from engine.match_engine import _run_combat_window
    defender = "b" if attacker == "a" else "a"
    active_view = _build_combat_view(gs, attacker, active=True)
    opp_view    = _build_combat_view(gs, defender)
    active_apl  = gs.apl_a if attacker == "a" else gs.apl_b
    opp_apl     = gs.apl_b if attacker == "a" else gs.apl_a
    active_view._self_apl = active_apl
    active_view._match_opp_apl = opp_apl
    active_view._match_opp = opp_view
    opp_view._self_apl = opp_apl
    opp_view._match_opp_apl = active_apl
    opp_view._match_opp = active_view
    loss_log = _watch(active_view, opp_view)
    _run_combat_window(active_view, active_apl, opp_view, opp_apl, window=window)
    _sync_view(gs, attacker, active_view, loss_log)   # tricks that burn or cost life (#23)


def _resolve_combat(gs: TwoPlayerGameState, attacker: str):
    """
    Combat with keyword awareness (Phase 3, 2026-04-27).

    Attacker sends all non-summoning-sick creatures. Defender blocks
    optimally (biggest blocker blocks biggest attacker, subject to
    flying/reach restrictions). Damage resolves in two steps for
    first strike / double strike. Lifelink, deathtouch, trample,
    indestructible all honored.

    Vigilance is no-op (match-runner doesn't model tap state).
    Menace not modeled (not BE-relevant, deferred).

    Returns a 6-tuple: (damage_dealt, attacker_losses, defender_losses,
    lifelink_gain, defender_lifelink_gain, creatures_hit). Lifelink gains
    are applied to each player's life by the caller.
    """
    from engine.keywords import KWTag

    # Continuous abilities (delirium) are checked again as combat starts: the
    # graveyard may have filled during the main phase, on either side.
    for _p in ("a", "b"):
        _v = _PhaseView(mainboard=[], on_play=True)
        _v.zones.battlefield = getattr(gs, "bf_" + _p)
        _v.zones.graveyard = getattr(gs, "gy_" + _p, [])   # unit tests build bare states
        _v._opp_life = getattr(gs, "life_" + ("b" if _p == "a" else "a"), 20)
        _v._check_continuous()

    # R5: when the loyalty gate is ON, a planeswalker must NOT be admitted to the
    # blocker pool (planeswalkers can't block) so the attack-the-walker branch can
    # target it. Gate OFF -> _pw_blockable is always True -> blocker list is
    # byte-identical to the legacy filter (which only excluded lands).
    pw_gate = _pw_match_gate(gs)

    def _pw_blockable(c):
        return (not pw_gate
                or "planeswalker" not in (getattr(c, "type_line", "") or "").lower())

    # Phase 3.5 Stage B: attacker filter ORs with KWTag.HASTE (so Ragavan
    # cast T1 can attack T1) and excludes KWTag.DEFENDER (defender
    # creatures can't attack). Blockers filter excludes
    # tapped_from_attack creatures (vigilance no-ops the tap).
    if attacker == "a":
        attackers = [c for c in gs.bf_a
                     if not c.is_land()
                     and _can_fight(c)
                     and KWTag.DEFENDER not in c.tags
                     and _pw_blockable(c)
                     and (not getattr(c, 'summoning_sickness', False)
                          or KWTag.HASTE in c.tags)]
        blockers  = [c for c in gs.bf_b
                     if not c.is_land()
                     and _can_block(c)
                     and not getattr(c, 'tapped_from_attack', False)
                     and _pw_blockable(c)]
    else:
        attackers = [c for c in gs.bf_b
                     if not c.is_land()
                     and _can_fight(c)
                     and KWTag.DEFENDER not in c.tags
                     and _pw_blockable(c)
                     and (not getattr(c, 'summoning_sickness', False)
                          or KWTag.HASTE in c.tags)]
        blockers  = [c for c in gs.bf_a
                     if not c.is_land()
                     and _can_block(c)
                     and not getattr(c, 'tapped_from_attack', False)
                     and _pw_blockable(c)]

    # #134: in a match the pilots choose attacks and blocks; the engine only
    # keeps what is legal. Before this every eligible creature attacked and
    # the defender always blocked biggest-on-biggest, so no pilot's combat
    # logic ever ran on this engine. The goldfish path has no pilots and
    # keeps the old behaviour.
    defender = "b" if attacker == "a" else "a"
    atk_apl = getattr(gs, "apl_" + attacker, None)
    def_apl = getattr(gs, "apl_" + defender, None)
    pilots = (hasattr(atk_apl, "declare_attackers")
              and hasattr(def_apl, "declare_blockers"))
    if pilots and attackers:
        atk_view = _build_combat_view(gs, attacker, active=True)
        def_view = _build_combat_view(gs, defender)
        # The hooks read the opponent's damage total through _opp_gs.
        atk_apl._opp_gs, def_apl._opp_gs = def_view, atk_view
        blockers = [c for c in blockers if not getattr(c, 'tapped', False)]
        atk_bf = gs.bf_a if attacker == "a" else gs.bf_b
        before = {id(c) for c in atk_bf}
        # Attack-trigger effects the hook applies to its views (Phlage's 3
        # damage and 3 life) reach the match state once, like any phase.
        loss_log = _watch(atk_view, def_view)
        # The attacker sizes up only the blockers the engine will allow.
        with _pilot_legality(gs, _unready(gs.bf_b if attacker == "a" else gs.bf_a, blockers)):
            named = atk_apl.declare_attackers(atk_view, def_view) or []
        _sync_view(gs, attacker, atk_view, loss_log)
        # A lethal attack trigger ends the game here (CR 704.5a): no blocks,
        # no combat damage. The caller's life check records the result.
        if gs.life_a <= 0 or gs.life_b <= 0:
            return 0, [], [], 0, 0, 0
        chosen = {id(c) for c in named}
        # A creature the hook put onto the battlefield attacking (Mobilize
        # Warriors) is attacking without being declared: no tap or
        # summoning-sickness check applies to it (CR 508.4).
        entered = [c for c in atk_bf if id(c) not in before and id(c) in chosen
                   and not c.is_land() and _can_fight(c)]
        attackers = [c for c in attackers
                     if id(c) in chosen and not getattr(c, 'tapped', False)] + entered

    if not attackers:
        return 0, [], [], 0, 0, 0

    # --- R2 gate: WINDOW 1 (post-attackers, pre-blockers) ---
    # gate_on is False for every non-tempo deck and for the goldfish path
    # (no apl_a/apl_b), so the block below is unreached and combat stays
    # byte-identical (design 1.3).
    gate_on = _instant_combat_enabled_runner(gs)
    if gate_on:
        _run_combat_window_runner(gs, attacker, window=1)
        # A removal response may have moved a creature bf -> gy on the shared
        # lists; drop it from the local attacker/blocker working lists.
        atk_bf = gs.bf_a if attacker == "a" else gs.bf_b
        def_bf = gs.bf_b if attacker == "a" else gs.bf_a
        attackers = [a for a in attackers if a in atk_bf]
        blockers  = [b for b in blockers  if b in def_bf]
        if not attackers:
            return 0, [], [], 0, 0, 0

    # Phase 3.5 Stage B: mark non-vigilance attackers as tapped from attack.
    # Vigilance creatures don't tap to attack, so they remain available
    # to block on opponent's next turn.
    for atk in attackers:
        if KWTag.VIGILANCE not in atk.tags:
            atk.tapped_from_attack = True

    # Sunset Saboteur attack trigger -- "Whenever this creature attacks, put
    # a +1/+1 counter on target creature an opponent controls." The target
    # is opp's CHOICE; we model as their largest power creature (best pick).
    # If opp has no creatures, the trigger does nothing (no legal target).
    # Note: APL attacks SS unconditionally, so this drawback fires more often
    # in sim than a smart human pilot would let it. Real-play impact is
    # smaller -- pilot would skip attack when no legal-but-useless target.
    sunset_count = sum(1 for a in attackers if a.name == "Sunset Saboteur")
    if sunset_count > 0:
        # Defending player's battlefield = side that's NOT attacking.
        # Real card text targets ANY creature an opponent controls --
        # including Defender creatures.
        defender_bf = gs.bf_b if attacker == "a" else gs.bf_a
        defender_creatures = [c for c in defender_bf
                              if not c.is_land()
                              and getattr(c, 'power', None) is not None]
        for _ in range(sunset_count):
            if not defender_creatures:
                break  # No legal target -- trigger fizzles
            target = max(defender_creatures, key=_safe_power)
            try:
                target.power = str(int(target.power) + 1)
                target.toughness = str(int(target.toughness) + 1)
                gs._log(f"  Sunset Saboteur attack trigger: +1/+1 to {target.name} "
                        f"(now {target.power}/{target.toughness})")
            except (ValueError, TypeError):
                pass

    # Azure Beastbinder attack trigger -- "Whenever this creature attacks,
    # up to one target ARTIFACT, CREATURE, or PLANESWALKER an opponent
    # controls loses all abilities until your next turn. If creature,
    # base P/T 2/2 too." (Cannot target enchantments.)
    #
    # Priority ranking for target choice (best first):
    #   T1: Opp planeswalkers (Kaito, Aang, Ral, etc.) -- removing
    #       loyalty abilities is huge tempo
    #   T2: High-value artifacts with activated/triggered abilities
    #       (Monument to Endurance, Resonating Lute, Cryogen Relic,
    #       Cauldron of Essence, Springleaf Drum, Ghost Vacuum)
    #   T3: Combat-engine creatures (Slickshot, Sunderflock, Mightform,
    #       Lumbering Worldwagon, Sage of the Skies)
    #   T4: Largest-power opp creature
    #
    # NOTE: Stormchaser's Talent / Earthbender Ascension / Sapling
    # Nursery are ENCHANTMENTS -- Beastbinder cannot target them.
    abb_count = sum(1 for a in attackers if a.name == "Azure Beastbinder")
    if abb_count > 0:
        defender_bf = gs.bf_b if attacker == "a" else gs.bf_a
        priority_artifacts = {"Monument to Endurance", "Resonating Lute",
                              "Cryogen Relic", "Cauldron of Essence",
                              "Springleaf Drum", "Ghost Vacuum",
                              "Aether Vial", "Soul-Guide Lantern"}
        priority_creatures = {"Slickshot Show-Off", "Sunderflock",
                              "Mightform Harmonizer", "Lumbering Worldwagon",
                              "Sage of the Skies", "Stormchaser",
                              "Eddymurk Crab", "Hearth Elemental",
                              "Quantum Riddler"}
        # T1: planeswalkers (any opp PW)
        pw_targets = [c for c in defender_bf
                      if 'Planeswalker' in (c.type_line or '')]
        # T2: priority artifacts
        artifact_targets = [c for c in defender_bf
                            if c.name in priority_artifacts
                            and 'Artifact' in (c.type_line or '')]
        # T3: priority creatures
        priority_creature_targets = [c for c in defender_bf
                                     if c.name in priority_creatures
                                     and c.has(Tag.CREATURE)]
        # T4: any other creature (largest-power fallback)
        non_priority_creatures = [c for c in defender_bf
                                  if c.has(Tag.CREATURE) and not c.is_land()
                                  and c not in priority_creature_targets
                                  and getattr(c, 'power', None) is not None]
        for _ in range(abb_count):
            target = None
            if pw_targets:
                target = pw_targets.pop(0)
            elif artifact_targets:
                target = artifact_targets.pop(0)
            elif priority_creature_targets:
                target = priority_creature_targets.pop(0)
            elif non_priority_creatures:
                target = max(non_priority_creatures, key=_safe_power)
                non_priority_creatures.remove(target)
            if target is None:
                continue
            target._abilities_stripped = True
            # Stash original keyword tags so we can restore later
            target._beastbind_stashed_tags = set(target.tags)
            try:
                # Strip keyword abilities (flying, deathtouch, lifelink, etc.)
                # so the target loses combat-relevant keywords
                for kw in (KWTag.FLYING, KWTag.DEATHTOUCH, KWTag.LIFELINK,
                           KWTag.TRAMPLE, KWTag.HASTE, KWTag.MENACE,
                           KWTag.VIGILANCE, KWTag.REACH, KWTag.INDESTRUCTIBLE):
                    target.tags.discard(kw)
                # Override base P/T to 2/2 if creature
                if target.has(Tag.CREATURE):
                    target._beastbind_orig_power = target.power
                    target._beastbind_orig_toughness = target.toughness
                    target.power = "2"
                    target.toughness = "2"
            except (ValueError, TypeError):
                pass

    # Preacher of the Schism attack triggers -- two life-total-conditional
    # triggers fire on attack:
    #   - If opp has most life (or tied): create 1/1 lifelink Vampire token
    #   - If you have most life (or tied): draw a card + lose 1 life
    preacher_count = sum(1 for a in attackers if a.name == "Preacher of the Schism")
    if preacher_count > 0:
        attacker_life = gs.life_a if attacker == "a" else gs.life_b
        defender_life = gs.life_b if attacker == "a" else gs.life_a
        for _ in range(preacher_count):
            if defender_life >= attacker_life:
                # Opp has most life -- token trigger
                # Add a 1/1 lifelink Vampire token to attacker's board
                attacker_bf = gs.bf_a if attacker == "a" else gs.bf_b
                from data.card import Card, Tag as _Tag
                token = Card(name="Vampire Token", mana_cost="", cmc=0,
                             type_line="Token Creature - Vampire",
                             power="1", toughness="1", colors=["W"])
                token.tags = {_Tag.CREATURE, KWTag.LIFELINK}
                token.summoning_sickness = True
                attacker_bf.append(token)
            if attacker_life >= defender_life:
                # You have most life -- draw + lose 1
                if attacker == "a":
                    gs.life_a -= 1
                    if gs.lib_a:
                        gs.hand_a.append(gs.lib_a.pop(0))
                else:
                    gs.life_b -= 1
                    if gs.lib_b:
                        gs.hand_b.append(gs.lib_b.pop(0))

    # Slickshot Show-Off: +2/+0 per noncreature spell cast this turn (power only)
    _SLICKSHOT_NAMES = {"Slickshot Show-Off"}
    n_spells = gs.noncreature_spells_a if attacker == "a" else gs.noncreature_spells_b
    slickshot_boosted = []
    if n_spells > 0:
        for atk in attackers:
            if atk.name in _SLICKSHOT_NAMES:
                try:
                    orig_pwr = atk.power
                    atk.power = str(int(atk.power) + n_spells * 2)
                    slickshot_boosted.append((atk, orig_pwr))
                except (ValueError, TypeError):
                    pass

    # Battle cry (rule 702.92): "Whenever this creature attacks, each OTHER
    # attacking creature gets +1/+0 until end of turn." Static battle cry
    # (Signal Pest, Sanguine Evangelist) = 1 instance; Reckless Pyrosurfer
    # accumulates 1 instance per landfall this turn (c._battle_cry_instances,
    # set by card_effects.on_landfall during the main phase via the per-turn
    # GameState view -- whose battlefield aliases bf_a/bf_b). Each instance
    # triggers separately. +1/+0 is power-only, so we edit the power string
    # and restore it post-combat next to Slickshot -- mirrors
    # GameState._do_combat (game_state.py ~539). The per-turn reset of
    # _battle_cry_instances lives in _run_player_turn.
    _STATIC_BATTLE_CRY = {"Signal Pest", "Sanguine Evangelist"}

    def _bc_instances(c):
        return (1 if c.name in _STATIC_BATTLE_CRY else 0) \
            + getattr(c, "_battle_cry_instances", 0)

    battlecry_boosted = []   # (card, orig_power_str)
    total_bc = sum(_bc_instances(c) for c in attackers)
    if total_bc:
        for atk in attackers:
            # each OTHER attacker: total instances minus this creature's own
            # (a creature's battle cry never pumps itself)
            bonus = total_bc - _bc_instances(atk)
            if bonus <= 0:
                continue
            try:
                orig_pwr = atk.power
                atk.power = str(int(atk.power) + bonus)
                battlecry_boosted.append((atk, orig_pwr))
            except (ValueError, TypeError):
                pass

    atk_sorted = sorted(attackers, key=lambda c: -_safe_power(c))
    blk_sorted = sorted(blockers,  key=lambda c: -_safe_power(c))

    # Blocker assignment (Phase 3.5 Stage A): full evasion coverage via
    # _legal_blockers helper. Each attacker gets a LIST of blockers
    # (menace requires 2+; unblockable / unsatisfiable -> empty list).
    # Defender prioritizes biggest attackers first; uses biggest legal
    # blockers; for menace attackers, assigns 2 if available else 0.
    available_blockers = list(blk_sorted)
    assignments = {}  # id(attacker) -> list[blocker]
    asked = None
    if pilots:
        # Eligibility as of now: window 1 or an attack trigger may have
        # tapped or removed a blocker. The pilot sees every other creature
        # (Kaito off its own turn, effect-tapped) as tapped.
        def_bf = gs.bf_b if attacker == "a" else gs.bf_a
        live = {id(c) for c in def_bf}
        available_blockers = [b for b in available_blockers
                              if id(b) in live and not getattr(b, 'tapped', False)]
        # Fresh views: window 1 and attack triggers may have changed life
        # and damage totals since the attack hook ran.
        atk_view = _build_combat_view(gs, attacker, active=True)
        def_view = _build_combat_view(gs, defender)
        atk_apl._opp_gs, def_apl._opp_gs = def_view, atk_view
        with _pilot_legality(gs, _unready(def_bf, available_blockers)):
            asked = def_apl.declare_blockers(def_view, atk_view, atk_sorted) or {}
    for atk in atk_sorted:
        pool = available_blockers
        if asked is not None:   # #134: only the blockers the pilot named
            want = {id(b) for b in asked.get(id(atk), [])}
            pool = [b for b in available_blockers if id(b) in want]
        legal = _legal_blockers(atk, pool)
        if not legal:
            assignments[id(atk)] = []
            continue
        needed = 2 if KWTag.MENACE in atk.tags else 1
        if len(legal) < needed:
            # Can't satisfy menace -- attacker goes unblocked
            assignments[id(atk)] = []
            continue
        chosen = legal if asked is not None else legal[:needed]   # a pilot may gang-block
        assignments[id(atk)] = chosen
        taken = {id(b) for b in chosen}
        available_blockers = [b for b in available_blockers if id(b) not in taken]

    # --- R2 gate: WINDOW 2 (post-blockers, pre-combat-damage) ---
    # Canonical combat-trick window. Pump mutates a creature's counters on the
    # shared lists; effective_power/_toughness (read by _safe_power/_safe_toughness
    # at the strike step below) reflect it for free -- no damage-routine change.
    # gate_on was computed at WINDOW 1; the whole block is unreached when OFF.
    #
    # Trilogy-integration ordering: WINDOW 2 runs BEFORE R5's pw-assignment so a
    # window-2 removal/pump that kills an attacker prunes atk_sorted FIRST; R5's
    # pw-assignment below then reads the post-window-2 atk_sorted/assignments.
    # The two gates stay independent -- R2-only leaves pw_assignment empty, R5-only
    # skips this block, both-off reaches neither (pw_assignment defaults to {}).
    if gate_on:
        _run_combat_window_runner(gs, attacker, window=2)
        # A removal response could have killed a creature mid-window: drop dead
        # attackers from assignments and dead blockers from each assignment list.
        atk_bf = gs.bf_a if attacker == "a" else gs.bf_b
        def_bf = gs.bf_b if attacker == "a" else gs.bf_a
        atk_sorted = [a for a in atk_sorted if a in atk_bf]
        for k in list(assignments.keys()):
            assignments[k] = [b for b in assignments[k] if b in def_bf]

    # R5: gated attackable-planeswalker assignment. An UNBLOCKED attacker may be
    # routed at an opposing planeswalker instead of the player's face (CR 508.1 /
    # 306.5b: combat damage to a PW is removed as loyalty). Gate OFF -> the dict
    # stays empty, the strike-step PW branch is never entered, combat is
    # byte-identical. Heuristic (two-sided, zero-RNG): if the unblocked attack is
    # NOT lethal to the face, divert ONE attacker per walker (largest attacker ->
    # the walker nearest its ultimate, i.e. highest loyalty); the rest still hit
    # the face. If the attack IS lethal, take the kill and divert nothing.
    pw_assignment = {}  # id(attacker) -> planeswalker card
    if pw_gate:
        defender_bf = gs.bf_b if attacker == "a" else gs.bf_a
        defender_life = gs.life_b if attacker == "a" else gs.life_a
        opp_pws = [c for c in defender_bf
                   if "planeswalker" in (getattr(c, "type_line", "") or "").lower()
                   and (getattr(c, "loyalty", 0) or 0) > 0]
        if opp_pws:
            unblocked = [a for a in atk_sorted if not assignments.get(id(a))]
            total_unblocked = sum(_safe_power(a) for a in unblocked)
            if total_unblocked < defender_life:
                walkers = sorted(opp_pws,
                                 key=lambda p: -(getattr(p, "loyalty", 0) or 0))
                pool = sorted(unblocked, key=lambda a: -_safe_power(a))
                for pw_card in walkers:
                    if not pool:
                        break
                    chosen_atk = pool.pop(0)   # one attacker per walker
                    pw_assignment[id(chosen_atk)] = pw_card

    # Damage steps live in match_state.combat_damage, shared with the
    # match_engine path (#13). KWTag-only keyword test: this runner does not
    # fall back to oracle text.
    from engine.match_state import combat_damage

    def _has(c, kw):
        return kw.replace(" ", "_") in c.tags

    def _divert_to_pw(atk, atk_pwr):
        """R5: an unblocked attacker routed at an opposing planeswalker removes
        loyalty instead of hitting the player. It is committed to the walker,
        so it deals nothing if the walker is already gone (no trample-over-PW
        in v1). Returns damage dealt (lifelink counts it); None = not routed."""
        pw_target = pw_assignment.get(id(atk))
        if pw_target is None:
            return None
        if (getattr(pw_target, "loyalty", 0) or 0) <= 0:
            return 0
        pw_target.loyalty -= atk_pwr
        if pw_target.loyalty <= 0:
            from engine import planeswalkers as _pw
            dbf = gs.bf_b if attacker == "a" else gs.bf_a
            dgy = gs.gy_b if attacker == "a" else gs.gy_a
            if pw_target in dbf:
                dbf.remove(pw_target)
                dgy.append(pw_target)
                _pw.note_pw_combat_death()
        return atk_pwr

    _dmg = combat_damage(atk_sorted, assignments, has=_has,
                         divert=_divert_to_pw if pw_assignment else None,
                         defender_life=getattr(gs, "life_b" if attacker == "a" else "life_a", None))
    total_dmg = _dmg.face
    lifelink_gain = _dmg.attacker_lifelink
    defender_lifelink_gain = _dmg.defender_lifelink
    creatures_hit_player = _dmg.hits_on_player   # for Enduring Curiosity trigger
    atk_losses = _dmg.dead_attackers
    blk_losses = _dmg.dead_blockers

    # Restore Slickshot power after damage is resolved
    for card, orig_pwr in slickshot_boosted:
        card.power = orig_pwr
    # Restore battle-cry power bonus (+1/+0 lasts until EOT but is only
    # consumed in the damage calc above; restore to keep state clean).
    for card, orig_pwr in battlecry_boosted:
        card.power = orig_pwr

    return total_dmg, atk_losses, blk_losses, lifelink_gain, defender_lifelink_gain, creatures_hit_player


class ComboKillSampler:
    """
    For combo decks that can't be modeled with simple creature deployment.
    Samples a kill turn from a pre-measured distribution and deals lethal
    damage on that turn, bypassing combat entirely.

    This gives realistic win/loss timing even without a full combo APL.
    """
    KILL_DISTS = {
        "dimir reanimator": {1: 5, 2: 40, 3: 35, 4: 15, 5: 5},
        "lotus combo":      {2: 5, 3: 30, 4: 40, 5: 20, 6: 5},
        "cephalid breakfast":{1: 2, 2: 30, 3: 45, 4: 18, 5: 5},
        "sneak and show":   {2: 10, 3: 40, 4: 35, 5: 10, 6: 5},
        "mono red painter": {3: 20, 4: 40, 5: 30, 6: 10},
        "doomsday":         {2: 10, 3: 35, 4: 35, 5: 15, 6: 5},
        "bant nadu":        {3: 15, 4: 40, 5: 35, 6: 10},
    }

    def __init__(self, archetype: str, rng: random.Random, dist: dict = None):
        """dist: kill-turn distribution to use for this sampler. Callers with a
        per-format table pass it here instead of writing into the class-level
        KILL_DISTS, which every later sampler in the process would inherit (#25)."""
        key = archetype.lower().replace(" ", "").replace("-", "")
        for k, v in ({} if dist else self.KILL_DISTS).items():
            if k.replace(" ", "") == key:
                dist = v
                break
        self.dist    = dist or {4: 50, 5: 30, 6: 20}
        self.rng     = rng
        self._kill_t = self._sample_kill()
        self.name    = archetype

    def _sample_kill(self) -> int:
        turns   = sorted(self.dist.keys())
        weights = [self.dist[t] for t in turns]
        total   = sum(weights)
        r       = self.rng.random() * total
        cumul   = 0
        for t, w in zip(turns, weights):
            cumul += w
            if r <= cumul:
                return t
        return turns[-1]

    def kills_on_turn(self, turn: int) -> bool:
        return turn == self._kill_t


def _opening_hand(gs: TwoPlayerGameState, player: str, apl) -> int:
    """Deal `player` a London-mulligan opening hand (#14) using the APL's own
    keep()/bottom() when it has them. Returns the number of mulligans taken."""
    from apl.mulligan import take_opening_hand
    a = player == "a"
    hand, library, mulligans = take_opening_hand(
        gs.lib_a if a else gs.lib_b,
        getattr(apl, "keep", None), getattr(apl, "bottom", None),
        on_play=gs.on_play if a else not gs.on_play,
        max_mulligans=3, rng=gs.rng, shuffle_first=False)
    if a:
        gs.hand_a, gs.lib_a = hand, library
    else:
        gs.hand_b, gs.lib_b = hand, library
    return mulligans


def _run_match_with_combo(
    apl_a, deck_a, combo_b: ComboKillSampler,
    on_play: bool, max_turns: int, rng: random.Random
) -> MatchResult:
    """
    Run a match where player B is a combo deck modeled by kill-turn sampling.
    Player A plays normally via _simple_play_turn; player B deals lethal on its kill turn.
    """
    result = MatchResult()
    gs = TwoPlayerGameState(deck_a, [], on_play=on_play, seed=rng.randint(0, 999999))

    # Opening hand for A only
    result.mulligans_a = _opening_hand(gs, "a", apl_a)

    for turn_num in range(1, max_turns + 1):
        gs.turn = turn_num
        gs.land_played_a = False
        gs.lands_played_a = 0

        def _combo_kills() -> bool:
            if not combo_b.kills_on_turn(turn_num):
                return False
            result.won = False; result.kill_turn = turn_num
            result.winner_damage = 20; result.turn_count = turn_num
            return True

        # A on the draw: the combo player's turn N comes BEFORE A's turn N, so
        # A does not get that turn's attack first (#31).
        if not on_play and _combo_kills():
            return result

        if turn_num > 1:
            for c in gs.bf_a:
                c.summoning_sickness = False

        if not (turn_num == 1 and on_play):
            gs.draw_a(1)

        _simple_play_turn(gs, "a")

        # Player A attacks (Phase 3: keyword-aware; _resolve_combat returns a 6-tuple)
        dmg, a_lost, b_lost, lifelink_gain, defender_lifelink_gain, creatures_hit = _resolve_combat(gs, "a")
        gs.damage_to_b += dmg
        gs.life_b      -= dmg
        gs.life_a      += lifelink_gain
        gs.life_b      += defender_lifelink_gain
        for c in a_lost: dies(gs.bf_a, gs.gy_a, c); gs.revolt_a = True

        if gs.life_b <= 0:
            result.won = True; result.kill_turn = turn_num
            result.winner_damage = gs.damage_to_b; result.turn_count = turn_num
            return result

        # A on the play: the combo player's turn N comes after A's turn N
        if on_play and _combo_kills():
            return result

    result.won = gs.damage_to_b > 0
    result.kill_turn = max_turns; result.turn_count = max_turns
    return result


def _board_view(gs: TwoPlayerGameState, player: str):
    view = _PhaseView(mainboard=[], on_play=True)
    view.turn = gs.turn
    view.zones.battlefield = gs.bf_a if player == "a" else gs.bf_b
    view.zones.graveyard = gs.gy_a if player == "a" else gs.gy_b
    view.revolt_this_turn = getattr(gs, "revolt_" + player)
    return view


def _end_step_triggers(gs: TwoPlayerGameState, active_player: str) -> None:
    """Beginning of the end step, the active player's own triggers:
    sacrifice-at-end-of-turn tokens go and impending permanents lose a time
    counter. GameState does this in _end(), which the match loop never calls."""
    _board_view(gs, active_player)._end_step_triggers()


def _cleanup_step(gs: TwoPlayerGameState) -> None:
    """Cleanup step, after the end step: "until end of turn" pumps wear off
    and animated lands revert, on BOTH battlefields (a creature pumped during
    the opponent's turn must not keep the pump)."""
    for player in ("a", "b"):
        _board_view(gs, player)._cleanup_step()
    gs.revolt_a = gs.revolt_b = False


def _run_end_step(gs: TwoPlayerGameState, active_player: str,
                  reactive_player: str, reactive_apl) -> None:
    """End step, in rules order: the active player's end-step triggers, the
    reactive player's window (pumps still on), then cleanup."""
    _end_step_triggers(gs, active_player)
    _run_end_step_window(gs, active_player, reactive_player, reactive_apl)
    _cleanup_step(gs)


def _run_end_step_window(gs: TwoPlayerGameState, active_player: str,
                  reactive_player: str, reactive_apl) -> None:
    """
    End-step window: reactive player's APL may flash instants/creatures
    at the end of the active player's turn (e.g. Floodpits Drowner during
    opponent's upkeep timing, Eddymurk Crab EOT bounce, etc.).

    Builds a GameState view for the reactive player and calls end_step_actions.
    """
    import os, sys
    # R4 (gated): the active player's beginning-of-end-step warp trigger. This
    # is the active player's own trigger and must fire regardless of whether
    # the reactive player has flash actions, so it runs BEFORE the reactive
    # early-returns below. Gate OFF -> pure no-op, end-step path byte-identical.
    if _warp_match_gate(gs):
        gs._tick_warp_player(active_player)
    if reactive_apl is None:
        return
    from engine.game_state import GameState
    from apl.match_apl import MatchAPL, RemovalAwareGoldfishAdapter

    match_apl = (reactive_apl if isinstance(reactive_apl, MatchAPL)
                 else RemovalAwareGoldfishAdapter(reactive_apl))
    if not hasattr(match_apl, 'end_step_actions'):
        return

    # ── Voice of Victory lock ─────────────────────────────────────────────
    # 'Your opponents can't cast spells during your turn.'
    # If active player controls Voice, the reactive player cannot cast
    # spells in this end-step window. Skip the call entirely.
    active_bf = gs.bf_a if active_player == "a" else gs.bf_b
    if any(c.name == "Voice of Victory" for c in active_bf):
        return

    if reactive_player == "a":
        on_play = gs.on_play
        hand, bf, gy, lib = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a
        life, land_played = gs.life_a, gs.lands_played_a
        opp_hand, opp_bf, opp_gy, opp_lib = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b
        opp_life = gs.life_b
    else:
        on_play = not gs.on_play
        hand, bf, gy, lib = gs.hand_b, gs.bf_b, gs.gy_b, gs.lib_b
        life, land_played = gs.life_b, gs.lands_played_b
        opp_hand, opp_bf, opp_gy, opp_lib = gs.hand_a, gs.bf_a, gs.gy_a, gs.lib_a
        opp_life = gs.life_a

    view = _PhaseView(mainboard=[], on_play=on_play)
    view.turn              = gs.turn
    view.zones.hand        = hand
    view.zones.battlefield = bf
    view.zones.graveyard   = gy
    view.zones.library     = lib
    view.life              = life
    view.lands_played_this_turn = land_played
    view.revolt_this_turn = getattr(gs, 'revolt_' + reactive_player)
    view.mana_pool = _land_pool(bf)   # reactive: full pool (see _turn_pool)

    opp_view = _PhaseView(mainboard=[], on_play=not on_play)
    opp_view.turn              = gs.turn
    opp_view.zones.hand        = opp_hand
    opp_view.zones.battlefield = opp_bf
    opp_view.zones.graveyard   = opp_gy
    opp_view.zones.library     = opp_lib
    opp_view.life              = opp_life
    view._match_opp = opp_view
    # In end_step, view is the REACTIVE player; opp's APL is the active player's APL
    view._match_opp_apl = gs.apl_b if active_player == "a" else gs.apl_a
    opp_view._match_opp_apl = gs.apl_a if active_player == "a" else gs.apl_b
    opp_view._match_opp = view
    # Reactive cast flag: cast_spell will check opp's Voice of Victory and
    # also enforce the High Noon symmetric lock against this player's
    # already-cast spells this turn.
    view._is_reactive_cast = True
    if reactive_player == "a":
        view.spells_cast_this_turn        = gs.spells_cast_a
        view.noncreature_spells_this_turn = gs.noncreature_spells_a
    else:
        view.spells_cast_this_turn        = gs.spells_cast_b
        view.noncreature_spells_this_turn = gs.noncreature_spells_b

    loss_log = _watch(view, opp_view)
    try:
        match_apl.end_step_actions(view, opp_view)
    except Exception as e:
        if os.environ.get("SIM_DEBUG"):
            raise
        print(f"  [WARN end_step {type(reactive_apl).__name__}: {e}]",
              file=sys.stderr)

    # Life and damage back (#23), then land/spell counters
    _sync_view(gs, reactive_player, view, loss_log)
    if reactive_player == "a":
        gs.land_played_a = view.land_played
        gs.lands_played_a = view.lands_played_this_turn
        gs.revolt_a = view.revolt_this_turn
        gs.spells_cast_a = getattr(view, 'spells_cast_this_turn', gs.spells_cast_a)
        gs.noncreature_spells_a = getattr(view, 'noncreature_spells_this_turn', gs.noncreature_spells_a)
    else:
        gs.land_played_b = view.land_played
        gs.lands_played_b = view.lands_played_this_turn
        gs.revolt_b = view.revolt_this_turn
        gs.spells_cast_b = getattr(view, 'spells_cast_this_turn', gs.spells_cast_b)
        gs.noncreature_spells_b = getattr(view, 'noncreature_spells_this_turn', gs.noncreature_spells_b)


def run_match(
    apl_a,
    deck_a:   list,
    apl_b,
    deck_b:   list,
    on_play:  bool = True,
    max_turns: int = 40,   # safety cap; see test_games_play_out
    seed:     int  = None,
) -> MatchResult:
    """
    Run a single match between two APLs.
    Returns MatchResult with winner, kill turn, and game data.

    With a seed, the same call replays the same game: the global `random`
    (zones.shuffle, card handlers) is seeded for the game and restored after.
    """
    # ponytail: the global generator is per process, so seeded games are safe
    # in sequence and across worker processes but not in concurrent threads.
    # Pass a game-owned Random to every consumer if threads are ever needed.
    if seed is None:
        return _run_match(apl_a, deck_a, apl_b, deck_b, on_play, max_turns, seed)
    state = random.getstate()
    random.seed(seed)
    try:
        return _run_match(apl_a, deck_a, apl_b, deck_b, on_play, max_turns, seed)
    finally:
        random.setstate(state)


def _run_match(apl_a, deck_a, apl_b, deck_b, on_play, max_turns, seed) -> MatchResult:
    result = MatchResult()
    gs = TwoPlayerGameState(deck_a, deck_b, on_play=on_play, seed=seed)
    # Stash APLs on TwoPlayerGameState so view-builders can wire
    # _match_opp_apl onto per-player GameStates (cast_spell needs this
    # to ask the opponent whether to counter).
    gs.apl_a = apl_a
    gs.apl_b = apl_b

    # Opening hands: London mulligan, asking each APL's keep()/bottom() (#14)
    result.mulligans_a = _opening_hand(gs, "a", apl_a)
    result.mulligans_b = _opening_hand(gs, "b", apl_b)

    for turn_num in range(1, max_turns + 1):
        gs.turn = turn_num
        gs.land_played_a = False
        gs.lands_played_a = 0
        gs.land_played_b = False
        gs.lands_played_b = 0

        # Untap all creatures (remove summoning sickness for T2+)
        if turn_num > 1:
            for c in gs.bf_a + gs.bf_b:
                c.summoning_sickness = False

        # Phase 4 fix (2026-04-27): turn order respects on_play. The player
        # on the play goes first each turn (and skips draw on T1). Pre-fix,
        # A always acted first per loop iteration AND B always drew on T1
        # regardless of on_play, producing a structural ~6pp player-A
        # advantage in mirror matches.
        if on_play:
            first, first_apl   = "a", apl_a
            second, second_apl = "b", apl_b
        else:
            first, first_apl   = "b", apl_b
            second, second_apl = "a", apl_a

        # First player's turn (skips draw on T1 per Magic rules)
        if _run_player_turn(gs, first, first_apl,
                            skip_draw=(turn_num == 1),
                            result=result, turn_num=turn_num):
            return result
        # End-step: second player's APL may flash instants at end of first's turn
        _run_end_step(gs, first, second, second_apl)
        if _check_dead(gs, result, turn_num):
            return result

        # Second player's turn (always draws)
        if _run_player_turn(gs, second, second_apl,
                            skip_draw=False,
                            result=result, turn_num=turn_num):
            return result
        # End-step: first player's APL may flash instants at end of second's turn
        _run_end_step(gs, second, first, first_apl)
        if _check_dead(gs, result, turn_num):
            return result

    # Time out — call it based on life totals (R6 gated: inevitability tiebreaker when opted in)
    if _hidden_info_match_gate(gs):
        _sa = _inevitability_score(gs.life_a, gs.hand_a, gs.bf_a, gs.bf_b)
        _sb = _inevitability_score(gs.life_b, gs.hand_b, gs.bf_b, gs.bf_a)
        _score = (_sa > _sb) - (_sa < _sb)
    else:
        _score = 0
    _score = _score or ((gs.life_a > gs.life_b) - (gs.life_a < gs.life_b))
    if _score:
        result.won = _score > 0
    else:
        # Dead-even stall (#29): seeded coin flip instead of always B.
        result.won = gs.rng.random() < 0.5
        result.tie = True
    result.kill_turn = max_turns
    result.turn_count = max_turns
    return result


def _run_single_match(args):
    """Module-level worker for ProcessPoolExecutor — must be picklable."""
    (game_seed, apl_a_class, apl_b_class, deck_a, deck_b, on_play,
     use_combo_sampler, engine) = args
    random.seed(game_seed)
    fresh_apl_a = apl_a_class()
    fresh_apl_b = apl_b_class()
    if use_combo_sampler:
        rng = random.Random(game_seed)
        combo_b = ComboKillSampler(getattr(fresh_apl_b, 'name', 'unknown'), rng)
        return _run_match_with_combo(
            fresh_apl_a, deck_a, combo_b,
            on_play=on_play, max_turns=15, rng=rng,
        )
    if engine == "core":
        return _run_core_match(fresh_apl_a, deck_a, fresh_apl_b, deck_b,
                               on_play, game_seed)
    return run_match(fresh_apl_a, deck_a, fresh_apl_b, deck_b,
                     on_play=on_play, seed=game_seed)


def _run_core_match(apl_a, deck_a, apl_b, deck_b, on_play, seed) -> MatchResult:
    """One game on engine.match_engine, reported in this module's MatchResult
    shape so run_match_set aggregates both engines the same way (#62)."""
    from engine import match_engine  # local: match_engine is the newer module
    from apl.match_apl import MatchAPL, RemovalAwareGoldfishAdapter
    # Same wrapping the runner applies per turn: a goldfish-only APL plays
    # through the removal-aware adapter on either engine.
    apl_a, apl_b = (a if isinstance(a, MatchAPL) else RemovalAwareGoldfishAdapter(a)
                    for a in (apl_a, apl_b))
    m = match_engine.run_match(apl_a, deck_a, apl_b, deck_b,
                               on_play=on_play, seed=seed)
    return MatchResult(
        won=(m.winner == 'a'), kill_turn=m.kill_turn, turn_count=m.turn_count,
        loser_life=m.final_life_b if m.winner == 'a' else m.final_life_a,
        winner_damage=m.damage_by_a if m.winner == 'a' else m.damage_by_b,
        mulligans_a=m.mulligans_a, mulligans_b=m.mulligans_b,
        tie=m.win_method.endswith('_tie'),
    )


def run_match_set(
    apl_a,
    deck_a:    list,
    apl_b,
    deck_b:    list,
    n:         int  = 1000,
    on_play:   bool = True,
    seed:      int  = 42,
    mix_play_draw: bool = True,
    n_workers: int  = 1,
    engine:    str  = "runner",
) -> MatchSetResults:
    """
    Run N matches between two APLs. Returns aggregated results.
    If apl_b is a known combo archetype, uses ComboKillSampler for accuracy.
    mix_play_draw=True alternates who is on the play.

    engine="runner" (default) plays games on this module; engine="core" plays
    them on engine.match_engine with the same per-game seeds and play/draw
    order, so the two engines can be compared game for game (#62). The combo
    sampler replaces the opponent under either engine.
    """
    if engine not in ("runner", "core"):
        raise ValueError(f"engine must be 'runner' or 'core', got {engine!r}")
    results = MatchSetResults(n_games=n)
    rng = random.Random(seed)

    combo_keys = set(ComboKillSampler.KILL_DISTS.keys())
    b_name = getattr(apl_b, 'name', '').lower().replace(' ', '').replace('-','')
    use_combo_sampler = any(k.replace(' ','') == b_name for k in combo_keys)

    apl_a_class = type(apl_a)
    apl_b_class = type(apl_b)

    # Pre-generate per-game seeds and play/draw flags from the seeded rng.
    # Using per-game seeds (rather than chaining global random across games)
    # ensures bit-identical results across any n_workers value, because each
    # game always receives the same (game_seed, on_play) regardless of how
    # many workers are running. Determinism contract: same (n, seed, n_workers)
    # => identical aggregate for all n_workers >= 1.
    game_seeds   = [rng.randint(0, 999999) for _ in range(n)]
    game_on_plays = [(i % 2 == 0) if mix_play_draw else on_play for i in range(n)]

    saved_global_random_state = random.getstate()
    try:
        if n_workers <= 1:
            for i in range(n):
                # Per-game global seed: makes naked random.foo() consumers in
                # engine code (zones.shuffle, opponent.py, ~10 handler sites)
                # deterministic for this game independently of other games.
                random.seed(game_seeds[i])
                fresh_apl_a = apl_a_class()
                fresh_apl_b = apl_b_class()
                if use_combo_sampler:
                    combo_rng = random.Random(game_seeds[i])
                    combo_b = ComboKillSampler(
                        getattr(fresh_apl_b, 'name', 'unknown'), combo_rng)
                    match = _run_match_with_combo(
                        fresh_apl_a, deck_a, combo_b,
                        on_play=game_on_plays[i], max_turns=15, rng=combo_rng,
                    )
                elif engine == "core":
                    match = _run_core_match(fresh_apl_a, deck_a, fresh_apl_b,
                                            deck_b, game_on_plays[i],
                                            game_seeds[i])
                else:
                    match = run_match(fresh_apl_a, deck_a, fresh_apl_b, deck_b,
                                      on_play=game_on_plays[i],
                                      seed=game_seeds[i])
                if match.won:
                    results.a_wins += 1
                else:
                    results.b_wins += 1
                results.ties += match.tie
                results.kill_turns.append(match.kill_turn)
        else:
            game_args = [
                (game_seeds[i], apl_a_class, apl_b_class,
                 deck_a, deck_b, game_on_plays[i], use_combo_sampler, engine)
                for i in range(n)
            ]
            with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
                matches = list(pool.map(_run_single_match, game_args))
            for match in matches:
                if match.won:
                    results.a_wins += 1
                else:
                    results.b_wins += 1
                results.ties += match.tie
                results.kill_turns.append(match.kill_turn)
    finally:
        random.setstate(saved_global_random_state)

    results.avg_turns = sum(results.kill_turns) / n if n else 0
    return results
