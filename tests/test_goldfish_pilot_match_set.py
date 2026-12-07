"""#139: decks de-registered from a borrowed match APL fall back to
GoldfishAdapter(own goldfish APL). That pilot must survive the bulk drivers.

- run_match_set built fresh pilots with type(apl)(), which can't build a
  GoldfishAdapter (it needs its inner pilot): TypeError in-process and in
  worker processes.
- Modern Dimir's goldfish bottom() returned fewer cards than asked, so a
  strict (SIM_DEBUG=1) Bo3 raised on a deep mulligan.

Run: python tests/test_goldfish_pilot_match_set.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import APL_REGISTRY, get_match_apl
from apl.match_apl import GoldfishAdapter
from apl.dimir_midrange import DimirMidrangeAPL
from data.deck import load_deck_from_file
from engine.match_runner import run_match_set

KEY, OPP = "dimirmidrange", "borosenergylowcurve"


def _deck(key):
    return load_deck_from_file(APL_REGISTRY[key][2])


def test_match_set_builds_fresh_goldfish_adapter():
    apl = get_match_apl(KEY)
    assert isinstance(apl, GoldfishAdapter), type(apl)
    (deck, _), (opp_deck, _) = _deck(KEY), _deck(OPP)
    for workers in (1, 2):
        r = run_match_set(apl, deck, get_match_apl(OPP), opp_deck,
                          n=2, seed=7, n_workers=workers)
        assert r.a_wins + r.b_wins == 2, (workers, r.a_wins, r.b_wins)


def test_dimir_bottom_returns_exactly_n():
    deck, _ = _deck(KEY)
    pilot = DimirMidrangeAPL()
    lands = [c for c in deck if c.is_land()]
    spells = [c for c in deck if not c.is_land()]
    for hand in (spells[:7], lands[:2] + spells[:5], lands[:7], lands[:4] + spells[:3]):
        for n in range(len(hand) + 1):
            out = pilot.bottom(hand, n)
            assert len(out) == n and all(c in hand for c in out), (n, out)


def test_strict_bo3_runs():
    from engine.bo3_match import run_bo3_set
    os.environ["SIM_DEBUG"] = "1"
    try:
        (deck, sb), (opp_deck, opp_sb) = _deck(KEY), _deck(OPP)
        r = run_bo3_set(get_match_apl(KEY), deck, sb, get_match_apl(OPP),
                        opp_deck, opp_sb, n=3, seed=42)
        assert r.a_wins + r.b_wins == 3
    finally:
        del os.environ["SIM_DEBUG"]


def test_every_goldfish_pilot_key_bottoms_exactly_n():
    """The adapter completes a short inner bottom() for every flagged key,
    keeping the pilot's own first picks."""
    from mismodeled_matchups import BORROWED_APL
    for key in BORROWED_APL:
        apl = get_match_apl(key)
        deck, _ = _deck(key)
        lands = [c for c in deck if c.is_land()]
        spells = [c for c in deck if not c.is_land()]
        for hand in (spells[:7], lands[:7], lands[:2] + spells[:5],
                     lands[:5] + spells[:2], lands[:4] + spells[:3]):
            for n in range(len(hand) + 1):
                out = apl.bottom(hand, n)
                assert len(out) == n, (key, n, len(out))
                assert len({id(c) for c in out}) == n, (key, n, "dup")
                assert all(any(c is h for h in hand) for c in out), key
                own = list(apl.inner.bottom(hand, n) or [])[:n]
                if len({id(c) for c in own}) == len(own):
                    assert out[:len(own)] == own, (key, n, "own picks lost")


def test_strict_bo3_seeded_repros():
    """codex round-2 repros: zero or too few cards bottomed under SIM_DEBUG."""
    from engine.bo3_match import run_bo3_set
    os.environ["SIM_DEBUG"] = "1"
    try:
        for key, seed in (("dimiroculus", 4), ("orzhovblink", 1), ("golgaricontrol", 132)):
            (deck, sb), (opp_deck, opp_sb) = _deck(key), _deck(OPP)
            r = run_bo3_set(get_match_apl(key), deck, sb, get_match_apl(OPP),
                            opp_deck, opp_sb, sb_plan_a=(), sb_plan_b=(), n=1, seed=seed)
            assert r.a_wins + r.b_wins == 1, key
    finally:
        del os.environ["SIM_DEBUG"]


def test_cli_keeps_bo3_for_goldfish_pilot_keys():
    """run_matchup._run_fair used to Bo3 these keys because they were in
    MATCH_APL_REGISTRY. With no SB plan and no DB row they must still Bo3."""
    import engine.sideboard as sbmod
    import meta_bridge
    import run_matchup
    real_sb, real_db = sbmod.get_sb_plan, meta_bridge.get_real_matchup
    sbmod.get_sb_plan = lambda *a, **k: ([], [])
    meta_bridge.get_real_matchup = lambda *a, **k: None
    try:
        res = {}
        run_matchup._run_fair(res, "Dimir Midrange", "Boros Energy Lowcurve",
                              "modern", n=1, seed=42)
        assert res.get("g1_source") == "bo3" and res.get("sb_mode") == "real", res
    finally:
        sbmod.get_sb_plan, meta_bridge.get_real_matchup = real_sb, real_db


def test_pilot_resolvers_are_per_state():
    from engine.game_state import GameState
    a, b = GameState([]), GameState([])
    a.pilot_resolvers["X"] = lambda gs, c: None
    assert "X" not in b.pilot_resolvers and "X" not in GameState([]).pilot_resolvers
    try:
        GameState.pilot_resolvers["Y"] = None
        raise AssertionError("class default must be read-only")
    except TypeError:
        pass


def test_dimir_holds_counters_postcombat():
    """codex round 3: BaseAPL.main_phase2 cast-all fired the held counters.
    Both the raw goldfish path and the match adapter must keep them in hand,
    and still cast a non-held spell postcombat."""
    import copy
    from apl.dimir_midrange import HELD
    from engine.game_state import GameState
    deck, _ = _deck(KEY)
    by_name = {c.name: c for c in deck}
    for name in sorted(HELD) + ["Snapcaster Mage"]:
        for pilot in (DimirMidrangeAPL(), GoldfishAdapter(DimirMidrangeAPL())):
            gs = GameState([])
            gs.mana_pool.add("U", 3); gs.mana_pool.add("B", 3)
            card = copy.copy(by_name[name])
            gs.zones.hand = [card]
            pilot.main_phase(gs)
            pilot.main_phase2(gs)
            cast = card not in gs.zones.hand
            assert cast == (name not in HELD), (type(pilot).__name__, name, cast)


def test_dimir_bo3_never_casts_held():
    from apl.dimir_midrange import HELD
    from engine.bo3_match import run_bo3_set
    from engine.game_state import GameState
    real = GameState.cast_spell
    cast = []
    def spy(self, card):
        ok = real(self, card)
        if ok and card.name in HELD:
            cast.append(card.name)
        return ok
    GameState.cast_spell = spy
    try:
        (deck, sb), (opp_deck, opp_sb) = _deck(KEY), _deck(OPP)
        run_bo3_set(get_match_apl(KEY), deck, sb, get_match_apl(OPP), opp_deck,
                    opp_sb, sb_plan_a=(), sb_plan_b=(), n=3, seed=42)
    finally:
        GameState.cast_spell = real
    assert not cast, cast


if __name__ == "__main__":
    test_dimir_holds_counters_postcombat()
    test_dimir_bo3_never_casts_held()
    test_match_set_builds_fresh_goldfish_adapter()
    test_dimir_bottom_returns_exactly_n()
    test_strict_bo3_runs()
    test_every_goldfish_pilot_key_bottoms_exactly_n()
    test_strict_bo3_seeded_repros()
    test_cli_keeps_bo3_for_goldfish_pilot_keys()
    test_pilot_resolvers_are_per_state()
    print("test_goldfish_pilot_match_set: OK")
