"""Search on copied games (docs/PILOT-STEP2-DESIGN.md).

determinize()   hide what one player cannot see in a copy of the game
with_search     the same deck's pilot, but it tries its attacks and blocks on copies
                of the game and keeps the ones that win most
"""
import random


def determinize(run, viewer: str, rng: random.Random = None, keep_top: int = 0):
    """Make `run` (a COPY) honest from `viewer`'s seat ('a' or 'b').

    The viewer does not know the order of their own library, nor which of the opponent's
    unseen cards are in hand and which are still in the library. So: shuffle the viewer's
    library; pool the opponent's hand and library, shuffle, and deal the hand back to the
    same size. Everything public (battlefield, graveyards, exile) and the viewer's own hand
    stay as they are.
    ponytail: cards the viewer has been shown (Thoughtseize, a revealed hand) are shuffled
    away too. Track known cards per player when a search starts misjudging them.
    """
    rng = rng or random
    mine = run.mgs.gs_a if viewer == 'a' else run.mgs.gs_b
    theirs = run.mgs.gs_b if viewer == 'a' else run.mgs.gs_a
    # keep_top: cards on top of the viewer's library that they will have seen by the time
    # of the decision being searched (this turn's draw).
    rest = mine.zones.library[keep_top:]
    rng.shuffle(rest)
    mine.zones.library[keep_top:] = rest
    n = len(theirs.zones.hand)
    unseen = theirs.zones.hand + theirs.zones.library
    rng.shuffle(unseen)
    theirs.zones.hand[:] = unseen[:n]
    theirs.zones.library[:] = unseen[n:]
    return run


# ---------------------------------------------------------------- combat search
def _playout(twin, me, seed, stage):
    """Finish the turn in the copy from `stage`, then the game. True if `me` won."""
    import contextlib
    import io
    state = random.getstate()
    try:
        random.seed(seed)
        twin.mgs.rng.seed(seed)
        twin.global_random = None
        with contextlib.redirect_stdout(io.StringIO()):
            result = twin.finish_turn(stage)
            if result is None:
                result = continue_match(twin)
        return result.winner == me
    finally:
        random.setstate(state)


class _CombatSearch:
    """Mixin (see with_search). When asked for attackers or blockers it tries its own
    answer and a few neighbours on copies of the game, plays each copy to the end several
    times with the hidden cards re-dealt, and keeps the answer that won most."""
    __slots__ = ()               # same object layout as the pilot class it is mixed into
    search_playouts = 0          # playouts per candidate; 0 = plain pilot
    search_candidates = 8
    search_blocks = True
    _run = None                  # the live game, set at each turn start
    _forced_attack = None        # names to attack with: set on a copy, used once
    _forced_block = None         # [(attacker index, [battlefield indexes])]: same

    def on_turn_start(self, run, active):
        self._run = run

    def _seat(self):
        return 'a' if self._run.apl_a is self else 'b'

    @staticmethod
    def _eligible(gs):
        from engine.match_runner import _can_fight
        return [c for c in gs.zones.battlefield
                if not c.is_land() and _can_fight(c)
                and not getattr(c, 'summoning_sickness', False)
                and not getattr(c, 'tapped', False)]

    def _best(self, stage, candidates, arm):
        """candidates: [(answer, key)], own answer first. arm(twin_pilot, key) forces it."""
        me = self._seat()
        turn = self._run.turn
        best, best_wins = None, -1
        for answer, key in candidates:
            wins = 0
            for j in range(self.search_playouts):
                twin = self._run.copy()
                for pilot in (twin.apl_a, twin.apl_b):
                    if isinstance(pilot, _CombatSearch):
                        pilot.search_playouts = 0
                arm(twin.apl_a if me == 'a' else twin.apl_b, key)
                determinize(twin, me, random.Random(7919 * turn + j))
                wins += _playout(twin, me, 104729 * turn + j, stage)
            if wins > best_wins:                 # ties keep the earlier one: own answer first
                best, best_wins = answer, wins
        return best

    # ---- attack
    def declare_attackers(self, gs, opponent):
        own = super().declare_attackers(gs, opponent) or []
        forced, self._forced_attack = self._forced_attack, None
        if forced is not None:
            want, out = dict(forced), []
            for c in self._eligible(gs):
                if want.get(c.name, 0) > 0:
                    want[c.name] -= 1
                    out.append(c)
            return out
        if not self.search_playouts or self._run is None:
            return own
        eligible = self._eligible(gs)
        if not eligible:
            return own
        import collections
        own_ids = {id(c) for c in own}
        options = [list(own), list(eligible), []]
        for c in eligible:                       # own attack with one creature added or held back
            options.append([x for x in own if x is not c] if id(c) in own_ids else own + [c])
        seen, candidates = set(), []
        for o in options:
            key = tuple(sorted(collections.Counter(c.name for c in o).items()))
            if key not in seen:
                seen.add(key)
                candidates.append((o, key))
        candidates = candidates[:self.search_candidates]
        if len(candidates) < 2:
            return own

        def arm(pilot, key):
            pilot._forced_attack = dict(key)
        return self._best('attack', candidates, arm)

    # ---- block
    def declare_blockers(self, gs, opponent, attackers):
        own = super().declare_blockers(gs, opponent, attackers) or {}
        forced, self._forced_block = self._forced_block, None
        if forced is not None:
            field = gs.zones.battlefield
            return {id(attackers[i]): [field[j] for j in js]
                    for i, js in forced if i < len(attackers) and all(j < len(field) for j in js)}
        if (not self.search_playouts or not self.search_blocks or self._run is None
                or not attackers or self._run.combat is None):
            return own
        from engine.match_runner import _can_block
        from engine.match_state import legal_blockers
        field = gs.zones.battlefield
        pos = {id(c): j for j, c in enumerate(field)}
        att = {id(a): i for i, a in enumerate(attackers)}
        mine = [c for c in field if not c.is_land() and _can_block(c) and not getattr(c, 'tapped', False)]

        def as_key(assign):
            return tuple(sorted((att[k], tuple(sorted(pos[id(b)] for b in v)))
                                for k, v in assign.items() if k in att and v))

        options = [dict(own), {}]
        used = {id(b) for v in own.values() for b in v}
        for k in list(own):                      # own blocks with one block dropped
            options.append({x: v for x, v in own.items() if x != k})
        for a in sorted(attackers, key=lambda c: -(getattr(c, 'cmc', 0) or 0)):
            if id(a) in own:
                continue
            for b in legal_blockers(a, [c for c in mine if id(c) not in used]):
                extra = dict(own)
                extra[id(a)] = [b]               # own blocks plus one more single block
                options.append(extra)
        seen, candidates = set(), []
        for o in options:
            key = as_key(o)
            if key not in seen:
                seen.add(key)
                candidates.append((o, key))
        candidates = candidates[:self.search_candidates]
        if len(candidates) < 2:
            return own

        def arm(pilot, key):
            pilot._forced_block = [(i, list(js)) for i, js in key]
        return self._best('block', candidates, arm)


class _MainSearch(_CombatSearch):
    """Main-phase search for a pilot whose main_phase_match can be entered again with the
    phase under way (the generic pilot: play a land if none was played, cast what it can).
    One choice at a time: which land, then, again and again, cast one particular card /
    hand over to the plain policy / stop. Each choice is tried on copies."""
    __slots__ = ()
    search_main = True
    _forced_main = None          # ("land", name) | ("cast", name) | ("plain",) | ("stop",)

    def _do(self, gs, what):
        """Carry out one forced choice. True if the plain policy should then finish."""
        if what[0] == "land":
            card = next((c for c in gs.playable_lands() if c.name == what[1]), None)
            if card is not None:
                gs.play_land(card)
            gs.tap_lands()
            return True
        if what[0] == "cast":
            card = next((c for c in gs.zones.hand if c.name == what[1]
                         and gs.mana_pool.can_cast(c.mana_cost, c.cmc)), None)
            if card is not None:
                gs.cast_spell(card)
            return True
        return what[0] == "plain"

    def main_phase_match(self, gs, opponent):
        plain = super().main_phase_match
        forced, self._forced_main = self._forced_main, None
        if forced is not None:
            if self._do(gs, forced):
                plain(gs, opponent)
            return
        if not self.search_playouts or not self.search_main or self._run is None:
            return plain(gs, opponent)

        def arm(pilot, key):
            pilot._forced_main = key

        # Which land: only a question when there are different ones to play.
        lands = sorted({c.name for c in gs.playable_lands()}) if gs.can_play_land() else []
        if len(lands) > 1:
            pick = self._best('main', [(("land", n), ("land", n)) for n in lands[:4]], arm)
            self._do(gs, pick)
        elif lands:
            self._do(gs, ("land", lands[0]))
        else:
            gs.tap_lands()
        for _ in range(8):
            names = []
            for c in sorted(gs.zones.hand, key=lambda c: -(getattr(c, 'cmc', 0) or 0)):
                if (not c.is_land() and c.name not in names and (getattr(c, 'cmc', 0) or 0) > 0
                        and gs.mana_pool.can_cast(c.mana_cost, c.cmc)):
                    names.append(c.name)
            if not names:
                return
            options = [("plain",), ("stop",)] + [("cast", n) for n in names[:self.search_candidates - 2]]
            pick = self._best('main', [(o, o) for o in options], arm)
            if pick[0] == "plain":
                return plain(gs, opponent)
            if pick[0] == "stop":
                return
            self._do(gs, pick)


_CLASSES = {}


def with_search(pilot, playouts: int = 12, candidates: int = 8, blocks: bool = True):
    """A pilot of the same deck that searches its attacks (and blocks). `pilot` is any
    match pilot before its first game; the result is an instance of a subclass of its
    class, so everything else it does is unchanged. Use the result in its place."""
    base = type(pilot)
    cls = _CLASSES.get(base)
    if cls is None:
        name = "Searching" + base.__name__
        cls = type(name, (_CombatSearch, base), {})
        cls.__module__, cls.__qualname__ = __name__, name
        globals()[name] = cls                    # so copies of the game can be pickled
        _CLASSES[base] = cls
    smart = cls.__new__(cls)                     # same state, new class
    smart.__dict__.update(pilot.__dict__)
    smart.search_playouts, smart.search_candidates, smart.search_blocks = playouts, candidates, blocks
    return smart


def any_deck_pilot(playouts: int = 8, candidates: int = 8, main: bool = True, blocks: bool = True):
    """A pilot for any deck: it knows no deck, takes what the engine's card handlers do,
    and searches its lands, its casts, its attacks and its blocks on copies of the game.
    playouts=0 is the plain generic pilot."""
    from apl.match_apl import GenericMatchAPL
    name = "AnyDeckPilot"
    cls = globals().get(name)
    if cls is None:
        cls = type(name, (_MainSearch, GenericMatchAPL), {})
        cls.__module__, cls.__qualname__ = __name__, name
        globals()[name] = cls
    pilot = cls()
    pilot.search_playouts, pilot.search_candidates = playouts, candidates
    pilot.search_main, pilot.search_blocks = main, blocks
    return pilot


def with_attack_search(pilot, playouts: int = 12, candidates: int = 8):
    return with_search(pilot, playouts, candidates, blocks=False)


from engine.match_engine import continue_match      # noqa: E402  (match_engine does not import this module)
