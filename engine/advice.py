"""Questions about a position (engine/position.py), answered by playing it out.

win_rate()      how often the viewer wins from here, hidden cards re-dealt each time
win_curve()     that number for each position of a game: where it was won or lost
"""
import contextlib
import io
import random

from engine.match_engine import continue_match
from engine.position import load_position
from engine.search import determinize


def win_rate(pos: dict, key_a: str, key_b: str, viewer: str = "a", playouts: int = 60,
             strict: bool = True, skipped: list = None) -> float:
    """Share of playouts the viewer wins from `pos`, both decks piloted by their scripts.
    Each playout shuffles what the viewer cannot see (their own library order, the
    opponent's hand and library), so the number does not use hidden information.
    ponytail: scripted pilots on both sides, so this is 'how the scripts fare from here',
    and only as good as they are. One-sigma noise at 60 playouts is about 6 points."""
    from apl import get_match_apl
    with contextlib.redirect_stdout(io.StringIO()):
        base = load_position(pos, get_match_apl(key_a), get_match_apl(key_b),
                             strict=strict, skipped=skipped)
        wins = 0
        for j in range(playouts):
            twin = determinize(base.copy(), viewer, random.Random(9176 + j))
            wins += continue_match(twin, reseed=4409 + j).winner == viewer
    return wins / playouts


def win_curve(positions: list, key_a: str, key_b: str, viewer: str = "a", playouts: int = 60,
              strict: bool = True, skipped: list = None) -> list:
    """[(turn, to_play, win rate)] for a list of positions from one game, in order. The
    largest drop between two positions is where the game got away."""
    return [(p["turn"], p["to_play"], win_rate(p, key_a, key_b, viewer, playouts, strict, skipped))
            for p in positions]
