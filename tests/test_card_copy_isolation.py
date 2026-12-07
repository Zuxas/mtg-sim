"""#137: match_runner copies each card per game with a shallow copy plus its
own containers instead of deepcopy. That is only safe while a Card holds
nothing mutable below the first level -- this test fails if that changes,
and checks the fast copy really isolates games and gives identical results.

Run: python tests/test_card_copy_isolation.py
"""
import contextlib
import copy
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import engine.match_runner as mr  # noqa: E402
from data.card import copy_card  # noqa: E402
from data.deck import load_deck_from_file  # noqa: E402

FLAT = (str, int, float, bool, type(None), frozenset, tuple)
# Scryfall face data for double-faced cards: read by gs.transform(), never
# written, so sharing it between games is fine.
READ_ONLY = {"front_face", "back_face"}
sink = io.StringIO()


def _load(path):
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        r = load_deck_from_file(path)
    return r[0] if isinstance(r, tuple) else r


def test_cards_have_no_nested_mutables():
    bad = set()
    for path in sorted(glob.glob("decks/*.txt")):
        try:
            deck = _load(path)
        except Exception:
            continue
        for c in deck:
            for k, v in vars(c).items():
                if k in READ_ONLY:
                    continue
                items = v.values() if isinstance(v, dict) else v if isinstance(v, (list, set)) else [v]
                for x in items:
                    if not isinstance(x, FLAT) and not hasattr(x, "name") and not callable(x):
                        bad.add((type(c).__name__, k, type(x).__name__))
                    elif isinstance(v, (list, set, dict)) and isinstance(x, (list, set, dict)):
                        bad.add((type(c).__name__, k, "nested " + type(x).__name__))
    assert not bad, f"Card attributes a shallow copy would share between games: {sorted(bad)}"


def test_copy_is_isolated():
    card = _load("decks/boros_energy_modern.txt")[0]
    new = copy_card(card)
    assert new is not card
    for k, v in vars(card).items():
        if isinstance(v, (list, set, dict)):
            assert getattr(new, k) is not v, k


def test_same_results_as_deepcopy():
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class

    def run(key_a, key_b):
        out = []
        for k in (key_a, key_b):
            mod, cls = MATCH_APL_REGISTRY[k][:2]
            out.append((_load_class(mod, cls), _load(APL_REGISTRY[k][2])))
        (ca, da), (cb, db) = out
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            r = mr.run_match_set(ca(), da, cb(), db, n=60, seed=5)
        return {a: getattr(r, a) for a in dir(r)
                if not a.startswith("_") and isinstance(getattr(r, a), (int, float))}

    fast = mr._copy_card
    for pair in (("borosenergy", "amulettitan"), ("izzetprowessstandard", "selesnyalandfall")):
        got = run(*pair)
        mr._copy_card = copy.deepcopy
        try:
            want = run(*pair)
        finally:
            mr._copy_card = fast
        assert got == want, f"{pair}: fast copy changed results"


def test_goldfish_same_results_as_deepcopy():
    # The goldfish runner uses the same copy_card; same seed, same games.
    import engine.runner as gr
    from apl import APL_REGISTRY, _load_class

    def run(key):
        mod, cls, path = APL_REGISTRY[key]
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            r = gr.run_simulation(_load_class(mod, cls)(), _load(path), n=200, seed=5)
        return r.won_games, r.kill_turns, r.mulligans

    assert gr.copy_card is copy_card
    for key in ("borosenergy", "amulettitan"):
        got = run(key)
        gr.copy_card = copy.deepcopy
        try:
            want = run(key)
        finally:
            gr.copy_card = copy_card
        assert got == want, f"{key}: fast copy changed goldfish results"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
