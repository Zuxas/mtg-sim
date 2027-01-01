"""Search on copied games (docs/PILOT-STEP2-DESIGN.md).

determinize()   hide what one player cannot see in a copy of the game
SearchAttacks   a pilot wrapper that tries its attacks on copies and keeps the best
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


# ---------------------------------------------------------------- attack search
class _AttackSearch:
    """Mixin (see with_attack_search). At declare_attackers it tries its own attack and a
    few neighbours on copies of the game and keeps the one that won most playouts."""
    __slots__ = ()               # same object layout as the pilot class it is mixed into
    search_playouts = 0          # playouts per candidate; 0 = plain pilot
    search_candidates = 8
    _turn_start = None
    _forced_attack = None        # (turn, Counter of names): set on the copy inside a playout

    def __getstate__(self):
        d = dict(self.__dict__)
        d.pop('_turn_start', None)           # a copy of the game must not carry older copies
        return d

    def on_turn_start(self, run, active):
        if self.search_playouts:
            self._turn_start = (run.copy(), active)

    @staticmethod
    def _eligible(gs):
        from engine.match_runner import _can_fight
        return [c for c in gs.zones.battlefield
                if not c.is_land() and _can_fight(c)
                and not getattr(c, 'summoning_sickness', False)
                and not getattr(c, 'tapped', False)]

    def declare_attackers(self, gs, opponent):
        own = super().declare_attackers(gs, opponent) or []
        forced = self._forced_attack
        if forced is not None:
            if gs.turn != forced[0]:
                return own
            want, out = dict(forced[1]), []
            for c in self._eligible(gs):
                if want.get(c.name, 0) > 0:
                    want[c.name] -= 1
                    out.append(c)
            return out
        snap = self._turn_start
        if not self.search_playouts or snap is None:
            return own
        eligible = self._eligible(gs)
        if not eligible:
            return own
        pick = self._search(gs, snap, own, eligible)
        return own if pick is None else pick

    def _search(self, gs, snap, own, eligible):
        import collections
        start, me = snap
        own_ids = [id(c) for c in own]
        options = [list(own), list(eligible), []]
        for c in eligible:                       # own attack with one creature added or held back
            options.append([x for x in own if x is not c] if id(c) in own_ids else own + [c])
        seen, candidates = set(), []
        for o in options:
            key = tuple(sorted(collections.Counter(c.name for c in o).items()))
            if key not in seen:
                seen.add(key)
                candidates.append((o, dict(key)))
        candidates = candidates[:self.search_candidates]
        if len(candidates) < 2:
            return None
        turn = gs.turn
        skip_draw = turn == 1 and ((me == 'a') == start.on_play)
        best, best_wins = None, -1
        for o, names in candidates:
            wins = 0
            for j in range(self.search_playouts):
                twin = start.copy()
                for pilot in (twin.apl_a, twin.apl_b):
                    if isinstance(pilot, _AttackSearch):
                        pilot.search_playouts = 0
                mine = twin.apl_a if me == 'a' else twin.apl_b
                mine._forced_attack = (turn, names)
                determinize(twin, me, random.Random(7919 * turn + j), keep_top=0 if skip_draw else 1)
                import contextlib, io
                with contextlib.redirect_stdout(io.StringIO()):
                    result = continue_match(twin, reseed=104729 * turn + j)
                wins += 1 if result.winner == me else 0
            if wins > best_wins:                 # ties keep the earlier option: own attack first
                best, best_wins = o, wins
        return best


_CLASSES = {}


def with_attack_search(pilot, playouts: int = 12, candidates: int = 8):
    """Turn `pilot` (any match pilot, before its first game) into one that searches its
    attacks. Its class becomes a subclass of its own class, so everything else it does is
    unchanged. Returns the searching pilot; use it in place of `pilot`."""
    base = type(pilot)
    cls = _CLASSES.get(base)
    if cls is None:
        name = "Searching" + base.__name__
        cls = type(name, (_AttackSearch, base), {})
        cls.__module__, cls.__qualname__ = __name__, name
        globals()[name] = cls                    # so copies of the game can be pickled
        _CLASSES[base] = cls
    smart = cls.__new__(cls)                     # same state, new class
    smart.__dict__.update(pilot.__dict__)
    smart.search_playouts, smart.search_candidates = playouts, candidates
    return smart


from engine.match_engine import continue_match      # noqa: E402  (match_engine does not import this module)
