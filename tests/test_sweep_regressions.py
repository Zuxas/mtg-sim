"""Regression checks for bugs found in the 2026-11 repo sweep.

1. Amulet Titan must never lose to its own Summoner's Pact against an opponent
   that does nothing (it did in ~23% of games: Pact was cast on turn 1 or 2
   and the {2}{G}{G} upkeep payment was impossible).
2. No APL may cast a spell "for free" with `pay(...) if can_pay(...) else None`.
3. No dict literal in the registry / threat model / clock tables may repeat a
   key (Python silently keeps the last value).
4. No f-string logs an unescaped `{T}`.

Run: python tests/test_sweep_regressions.py
"""
import ast
import contextlib
import glob
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


class _Passive:
    """A fully passive opponent: every phase hook does nothing."""


def _passive_apl():
    from apl.match_apl import MatchAPL

    class Passive(MatchAPL):
        name = "Passive"

        def keep(self, *a, **k):
            return True

        def bottom(self, hand, n):
            return hand[:n]

        def main_phase(self, gs):
            pass

        def main_phase_match(self, gs, opp):
            pass

        def main_phase2(self, gs):
            pass

        def main_phase2_match(self, gs, opp):
            pass

        def end_step_actions(self, *a, **k):
            pass

        def declare_attackers(self, *a, **k):
            return []

        def declare_blockers(self, *a, **k):
            return {}

    return Passive


def test_amulet_never_loses_to_its_own_pact():
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class
    from data.deck import load_deck_from_file
    from engine.match_runner import run_match

    mod, cls_name = MATCH_APL_REGISTRY["amulettitan"][:2]
    cls = _load_class(mod, cls_name)
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        loaded = load_deck_from_file(APL_REGISTRY["amulettitan"][2])
    deck = loaded[0] if isinstance(loaded, tuple) else loaded
    passive = _passive_apl()
    apl = cls()  # one instance for every game, as the gauntlet does
    losses = []
    for seed in range(80):
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            r = run_match(apl, deck, passive(), deck, on_play=bool(seed % 2), seed=seed)
        if not r.won and getattr(r, "loser_life", 0) <= -900:      # unpaid Pact
            losses.append((seed, r.kill_turn))
    assert not losses, f"Amulet lost to its own Pact: {losses[:5]}"


def _amulet_goldfish(lands, pact_in_hand=True):
    """The Amulet pilot with these lands out, at upkeep-ready state."""
    from apl import amulet_titan as g
    from data.card import Card
    from engine.game_state import GameState
    pilot = g.AmuletTitanAPL()
    pilot.reset_game(); pilot.reset_turn()
    gs = GameState(mainboard=[], on_play=True)
    gs.turn = 5
    for name in lands:
        gs.zones.battlefield.append(Card(name=name, mana_cost="", cmc=0,
                                         type_line="Basic Land - Forest", colors=[]))
    if pact_in_hand:
        gs.zones.hand.append(Card(name=g.PACT, mana_cost="{0}", cmc=0, type_line="Instant",
                                  colors=["G"]))
    gs.zones.library = [Card(name=g.TITAN, mana_cost="{4}{G}{G}", cmc=6,
                             type_line="Creature - Giant", colors=["G"])]
    return g, pilot, gs


def test_pact_is_only_cast_with_the_payment_on_the_battlefield():
    g, pilot, gs = _amulet_goldfish(["Forest"] * 3)          # three mana: not yet
    assert not pilot._try_summoners_pact(gs) and not pilot._pact_owed
    g, pilot, gs = _amulet_goldfish(["Forest", "Urza's Cave", "Urza's Cave", "Urza's Cave"])
    assert not pilot._try_summoners_pact(gs)                  # four mana, one green
    g, pilot, gs = _amulet_goldfish(["Forest"] * 4)
    assert pilot._try_summoners_pact(gs) and pilot._pact_owed
    g, pilot, gs = _amulet_goldfish(["Gruul Turf", "Simic Growth Chamber"])   # two bounce lands
    assert pilot._try_summoners_pact(gs)


def test_paying_the_pact_costs_the_mana():
    """Upkeep used to pay {2}{G}{G}, then untap every land and empty the pool:
    the Pact was free. Five Forests pay it and leave one mana."""
    g, pilot, gs = _amulet_goldfish(["Forest"] * 5, pact_in_hand=False)
    pilot._pact_owed, pilot._pact_turn_cast = True, 4
    pilot.upkeep(gs)
    assert not pilot._pact_owed
    assert all(c.tapped for c in gs.zones.battlefield)
    assert gs.mana_pool.total() == 1
    g, pilot, gs = _amulet_goldfish(["Forest"] * 3, pact_in_hand=False)
    pilot._pact_owed, pilot._pact_turn_cast = True, 4
    pilot.upkeep(gs)
    assert gs.damage_dealt <= -900                            # cannot pay: loss


def _match_turn(engine, owes_pact):
    """One Amulet turn in a match: five Forests out, Amulet of Vigor ({1}) and
    Arboreal Grazer ({G}) in hand. `engine` sets the state each match loop
    hands the pilot. Returns (cards cast, mana left, pilot, gs)."""
    from apl import amulet_titan as g
    from apl.amulet_titan_match import AmuletTitanMatchAPL
    from data.card import Card
    from engine.game_state import GameState
    gs = GameState(mainboard=[], on_play=True)
    gs.turn = 5
    lands = [Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest", colors=[])
             for _ in range(5)]
    gs.zones.battlefield = list(lands)
    gs.zones.hand = [
        Card(name=g.AMULET, mana_cost="{1}", cmc=1, type_line="Artifact", colors=[]),
        Card(name=g.GRAZER, mana_cost="{G}", cmc=1, type_line="Creature - Beast",
             power="0", toughness="3", colors=["G"]),
    ]
    if engine == "runner":          # never untaps land cards; pool pre-filled, one a land
        for c in lands:
            c.tapped = True
        gs.mana_pool.flex = 5
    else:                           # core: untap step, then gs.tap_lands()
        gs.tap_lands()
    pilot = AmuletTitanMatchAPL()
    pilot._last_turn = 4            # mid-game
    pilot.inner._pact_owed, pilot.inner._pact_turn_cast = owes_pact, 4
    pilot.main_phase_match(gs, None)
    cast = 2 - len(gs.zones.hand)
    return cast, gs.mana_pool.total(), pilot, gs


def test_match_pilot_spends_each_land_once_in_both_engines():
    for engine in ("runner", "core"):
        cast, left, pilot, gs = _match_turn(engine, owes_pact=False)
        assert (cast, left) == (2, 3), (engine, cast, left)       # 5 mana, 2 spent
        cast, left, pilot, gs = _match_turn(engine, owes_pact=True)
        assert (cast, left) == (1, 0), (engine, cast, left)       # 4 to the Pact, 1 left
        assert not pilot.inner._pact_owed
        # second main phase: no untap, no new mana
        pilot.main_phase2(gs)
        assert len(gs.zones.hand) == 1 and gs.mana_pool.total() == 0, engine
        assert all(c.tapped for c in gs.zones.battlefield if c.is_land()), engine


def test_amulet_does_not_lose_to_its_pact_in_the_core_engine():
    from apl import APL_REGISTRY, MATCH_APL_REGISTRY, _load_class
    from data.deck import load_deck_from_file
    from engine.match_engine import run_match
    cls = _load_class(*MATCH_APL_REGISTRY["amulettitan"][:2])
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        deck = load_deck_from_file(APL_REGISTRY["amulettitan"][2])[0]
    passive, apl, wins, pact = _passive_apl(), cls(), 0, []
    for seed in range(30):
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            r = run_match(apl, list(deck), passive(), list(deck), on_play=bool(seed % 2), seed=seed)
        won = getattr(r, "winner", None) == "a" if hasattr(r, "winner") else bool(r.won)
        wins += won
        if not won and min(getattr(r, "final_life_a", 0), getattr(r, "loser_life", 0)) <= -900:
            pact.append(seed)
    assert not pact, f"lost to its own Pact in the core engine: {pact}"
    assert wins >= 27, wins


def test_amulet_pilot_changes_zone_lists_in_place():
    """The match loop hands a pilot aliased zone lists. The Amulet pilot used
    to rebind gs.zones.battlefield in six places; in a match that detached it
    from the real battlefield, and Titan and the fetched lands never arrived."""
    import re
    src = open("apl/amulet_titan.py", encoding="utf-8").read()
    body = src.replace(src[src.index("    def run_game("):src.index("    def main_phase(self")], "")
    rebinds = re.findall(r"zones\.(?:battlefield|hand|graveyard|library|exile)\s*=[^=]", body)
    assert not rebinds, rebinds                    # run_game builds its own game: allowed there
    # and in behaviour: a bounce land returning a land keeps the same list
    g, pilot, gs = _amulet_goldfish(["Forest", "Gruul Turf"], pact_in_hand=False)
    board = gs.zones.battlefield
    pilot._apply_bounce_return("Gruul Turf", gs)
    assert gs.zones.battlefield is board and [c.name for c in board] == ["Gruul Turf"]


def test_amulet_lands_put_in_tapped_give_no_mana_without_amulet():
    """Arboreal Grazer, Primeval Titan and Scapeshift put lands in tapped. The
    pilot tapped a Forest for mana anyway (found by the Oracle gate)."""
    from data.card import Card
    def forest():
        return Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest", colors=[])
    g, pilot, gs = _amulet_goldfish([], pact_in_hand=False)
    land = forest(); gs.zones.hand.append(land)
    assert pilot._place_land_on_bf(land, gs, enters_tapped=True) == 0
    assert land.tapped and gs.mana_pool.total() == 0
    land = forest(); gs.zones.hand.append(land)                 # an ordinary land drop
    assert pilot._place_land_on_bf(land, gs) == 1 and gs.mana_pool.total() == 1
    pilot._amulets = 1                                          # Amulet untaps it
    land = forest(); gs.zones.hand.append(land)
    assert pilot._place_land_on_bf(land, gs, enters_tapped=True) >= 1
    assert gs.mana_pool.total() >= 2


def test_spelunking_cave_gains_four_and_icetill_mills():
    from data.card import Card
    g, pilot, gs = _amulet_goldfish(["Forest"] * 3, pact_in_hand=False)
    gs.mana_pool.G = 3
    gs.zones.hand = [
        Card(name=g.SPELUNKING, mana_cost="{2}{G}", cmc=3, type_line="Enchantment", colors=["G"]),
        Card(name="Urza's Cave", mana_cost="", cmc=0, type_line="Land - Urza's Cave", colors=[]),
    ]
    gs.zones.library = [Card(name="Forest", mana_cost="", cmc=0,
                             type_line="Basic Land - Forest", colors=[]) for _ in range(5)]
    life = gs.life
    assert pilot._try_cast_spelunking(gs)
    assert gs.life == life + 4
    # Icetill Explorer: landfall, mill a card
    pilot._icetill_on_bf = True
    before = len(gs.zones.library), len(gs.zones.graveyard)
    land = gs.zones.library.pop()
    pilot._place_land_on_bf(land, gs, from_hand=False)
    assert (len(gs.zones.library), len(gs.zones.graveyard)) == (before[0] - 2, before[1] + 1)


def test_vexing_bauble_goes_before_a_free_pact():
    """Vexing Bauble counters a spell cast for no mana, the pilot's own Pact
    included. The pilot sacrifices the Bauble first, or does not cast."""
    from data.card import Card
    def bauble():
        return Card(name="Vexing Bauble", mana_cost="{1}", cmc=1, type_line="Artifact", colors=[])
    g, pilot, gs = _amulet_goldfish(["Forest"] * 5)
    gs.zones.battlefield.append(bauble()); pilot._vexing_on_bf = True
    assert not pilot._try_summoners_pact(gs) and not pilot._pact_owed      # no mana for the Bauble
    assert any(c.name == "Vexing Bauble" for c in gs.zones.battlefield)
    gs.mana_pool.G = 1
    gs.zones.library.insert(0, Card(name="Forest", mana_cost="", cmc=0,
                                    type_line="Basic Land - Forest", colors=[]))   # the Bauble's draw
    assert pilot._try_summoners_pact(gs) and pilot._pact_owed
    assert not any(c.name == "Vexing Bauble" for c in gs.zones.battlefield)
    assert gs.mana_pool.total() == 0


def test_amulet_cards_resolve_once():
    """The pilot resolves its own cards; the engine must not also run their
    handlers. With both, the goldfish killed on turn 6.05; it was checked at
    7.11."""
    from apl import amulet_titan as g
    from engine.game_state import GameState
    assert {g.GRAZER, g.SPELUNKING, g.TITAN, g.SCAPESHIFT, g.PACT} <= g.RESOLVED_HERE
    assert GameState.resolved_by_pilot == frozenset()         # opt-in, per game
    src = open("apl/amulet_titan.py", encoding="utf-8").read()
    assert src.count("gs.resolved_by_pilot = RESOLVED_HERE") == 3   # upkeep, main, main 2


def test_no_free_cast_pattern():
    bad = []
    pat = re.compile(r"\.pay\([^)]*\)\s+if\s+[^\n]*can_pay\([^)]*\)\s+else\s+None")
    for path in glob.glob("apl/**/*.py", recursive=True):
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            if pat.search(line):
                bad.append(f"{path}:{i}")
    assert not bad, f"spell cast without paying when can_pay() is false: {bad}"


def test_a_spell_is_not_cast_without_its_colours():
    """Eldrazi Ramp's Malevolent Rumble costs {1}{G}. With two colourless mana
    it used to resolve for free; it must now stay in hand, and resolve when
    the green is there."""
    from apl import MATCH_APL_REGISTRY, _load_class
    from data.card import Card
    src = open("apl/eldrazi_ramp_match.py", encoding="utf-8").read()
    assert 'if c.name == RUMBLE and avail >= 2 and gs.mana_pool.can_pay("{1}{G}", 2):' in src
    from engine.mana import ManaPool
    pool = ManaPool(); pool.add("C", 2)
    assert not pool.can_pay("{1}{G}", 2)            # colourless only: no
    pool = ManaPool(); pool.add("C", 1); pool.add("G", 1)
    assert pool.can_pay("{1}{G}", 2)                # one green: yes
    pool = ManaPool(); pool.add("G", 1)
    assert not pool.can_pay("{1}{G}", 2)            # not enough mana in total


def test_no_repeated_dict_keys():
    bad = []
    for path in ("apl/__init__.py", "apl/aware_match_apl.py", "sim_bridge.py", "engine/decision.py"):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            seen = set()
            for k in node.keys:
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    if k.value in seen:
                        bad.append(f"{path}:{k.lineno} {k.value!r}")
                    seen.add(k.value)
    assert not bad, f"repeated dict keys (last one silently wins): {bad}"


def test_no_unescaped_tap_symbol_in_fstrings():
    bad = []
    for path in glob.glob("apl/card_specs/*.py"):
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            if re.search(r'f"[^"]*(?<!\{)\{T\}(?!\})', line):
                bad.append(f"{path}:{i}")
    assert not bad, f"f-string uses {{T}} as a variable: {bad}"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as e:
                failed += 1
                print(f"FAIL {name}: {e}")
    sys.exit(1 if failed else 0)
