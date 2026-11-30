"""How many lands a player may play in a turn (CR 305.2).

One, plus whatever "you may play an additional land on each of your turns"
permanents are on the battlefield right now. GameState used to hold a single
land_played flag, so Icetill Explorer and Azusa gave nothing.

Run: python tests/test_land_plays.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.game_state import GameState

EXTRA_ONE = "You may play an additional land on each of your turns."
EXTRA_TWO = "You may play two additional lands on each of your turns."


def _forest():
    c = Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest")
    c.tags = {Tag.LAND}
    return c


def _permanent(name, text):
    c = Card(name=name, mana_cost="", cmc=0, type_line="Creature - Scout",
             power="2", toughness="4", oracle_text=text)
    c.tags = {Tag.CREATURE}
    return c


def _gs(*permanents, lands_in_hand=5):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
    gs.zones.battlefield = list(permanents)
    gs.zones.hand = [_forest() for _ in range(lands_in_hand)]
    gs.zones.library = [_forest() for _ in range(10)]
    return gs


def _play_all(gs):
    """Play lands until the engine refuses. Returns how many it allowed."""
    n = 0
    with contextlib.redirect_stdout(io.StringIO()):
        while any(c.is_land() for c in gs.zones.hand) and gs.play_land(
                next(c for c in gs.zones.hand if c.is_land())):
            n += 1
    return n


def _play_gy(gs):
    """Play graveyard lands until the engine refuses."""
    n = 0
    with contextlib.redirect_stdout(io.StringIO()):
        while any(c.is_land() for c in gs.zones.graveyard) and gs.play_land(
                next(c for c in gs.zones.graveyard if c.is_land())):
            n += 1
    return n


def test_one_land_a_turn():
    gs = _gs()
    assert _play_all(gs) == 1 and gs.land_played


def test_icetill_explorer_gives_a_second():
    assert _play_all(_gs(_permanent("Icetill Explorer", EXTRA_ONE))) == 2


def test_azusa_gives_two_more():
    assert _play_all(_gs(_permanent("Azusa, Lost but Seeking", EXTRA_TWO))) == 3


def test_allowances_stack():
    gs = _gs(_permanent("Icetill Explorer", EXTRA_ONE), _permanent("Icetill Explorer", EXTRA_ONE),
             _permanent("Azusa, Lost but Seeking", EXTRA_TWO))
    assert _play_all(gs) == 5


def test_a_conditional_allowance_is_not_granted():
    elf = _permanent("Thranduil's Company", "As long as you control another Elf, you may play "
                     "an additional land on each of your turns.")
    station = _permanent("Exploration Broodship", "Station\n3+ | You may play an additional land "
                         "on each of your turns.")
    druid = _permanent("Druid Class", "{2}{G}: Level 2\n" + EXTRA_ONE)
    druid.type_line = "Enchantment - Class"
    hothouse = _permanent("Case of the Locked Hothouse", EXTRA_ONE + "\nTo solve - You control "
                          "seven or more lands.")
    assert _play_all(_gs(elf, station, druid)) == 1
    assert _play_all(_gs(hothouse)) == 2       # the Case has it before it is solved


def test_nothing_gives_land_plays_back_mid_turn():
    """Only turn start resets the count. An APL or handler writing
    land_played = False would hand back plays already used."""
    import re
    hits = []
    for folder in ("apl", "engine"):
        for dirpath, _, files in os.walk(os.path.join(ROOT, folder)):
            for f in files:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(dirpath, f)
                for i, line in enumerate(open(path, encoding="utf-8", errors="replace"), 1):
                    if re.search(r"\bland_played\s*=\s*False", line) and not line.lstrip().startswith("#"):
                        hits.append(f"{os.path.relpath(path, ROOT).replace(os.sep, '/')}:{i}")
    allowed = [h for h in hits if h.split(":")[0] in
               ("engine/game_state.py", "engine/game_state_new.py", "engine/match_engine.py")]
    assert hits == allowed, sorted(set(hits) - set(allowed))


def test_losing_the_permanent_takes_the_extra_play_away():
    icetill = _permanent("Icetill Explorer", EXTRA_ONE)
    azusa = _permanent("Azusa, Lost but Seeking", EXTRA_TWO)
    gs = _gs(icetill, azusa)
    with contextlib.redirect_stdout(io.StringIO()):
        assert gs.play_land(gs.zones.hand[0]) and gs.play_land(gs.zones.hand[0])
        gs.zones.battlefield.remove(azusa)             # two played, two allowed now
        assert not gs.play_land(gs.zones.hand[0])
    assert gs.lands_played_this_turn == 2              # a refused play is not counted


def test_a_permanent_that_arrives_after_the_first_land_allows_another():
    gs = _gs()
    assert _play_all(gs) == 1
    gs.zones.battlefield.append(_permanent("Icetill Explorer", EXTRA_ONE))
    assert _play_all(gs) == 1


def test_the_count_resets_each_turn():
    gs = _gs(_permanent("Icetill Explorer", EXTRA_ONE))
    assert _play_all(gs) == 2
    with contextlib.redirect_stdout(io.StringIO()):
        gs._untap()
    assert gs.lands_played_this_turn == 0 and _play_all(gs) == 2


def test_a_fetched_land_is_put_onto_the_battlefield_not_played():
    gs = _gs(lands_in_hand=0)
    fetch = Card(name="Windswept Heath", mana_cost="", cmc=0, type_line="Land")
    fetch.tags = {Tag.LAND}
    gs.zones.hand = [fetch]
    with contextlib.redirect_stdout(io.StringIO()):
        assert gs.play_land(fetch)
    assert gs.lands_played_this_turn == 1
    assert sum(1 for c in gs.zones.battlefield if c.is_land()) == 1


GY_LANDS = "You may play lands from your graveyard."
ICETILL = EXTRA_ONE + "\n" + GY_LANDS + "\nLandfall - Whenever a land you control enters, mill a card."


def test_lands_in_the_graveyard_are_playable_only_with_permission():
    gs = _gs(lands_in_hand=0)
    gs.zones.graveyard = [_forest()]
    assert gs.playable_lands() == [] and _play_gy(gs) == 0
    gs = _gs(_permanent("Crucible of Worlds", GY_LANDS), lands_in_hand=0)
    gs.zones.graveyard = [_forest(), _forest()]
    assert _play_gy(gs) == 1                                   # still one play a turn
    assert len(gs.zones.graveyard) == 1 and gs.zones.count_lands_in_play() == 1


def test_a_played_graveyard_land_gives_mana_and_landfall():
    icetill = _permanent("Icetill Explorer", ICETILL)
    gs = _gs(icetill, lands_in_hand=0)
    gs.zones.graveyard = [_forest(), _forest()]
    library = len(gs.zones.library)
    assert _play_gy(gs) == 2                                   # Icetill: two plays, both from the graveyard
    assert gs.mana_pool.total() == 2
    assert len(gs.zones.library) == library - 2                # its landfall milled once per land


def test_a_fetch_comes_back_from_the_graveyard_each_turn():
    gs = _gs(_permanent("Icetill Explorer", ICETILL), lands_in_hand=0)
    fetch = Card(name="Fabled Passage", mana_cost="", cmc=0, type_line="Land")
    fetch.tags = {Tag.LAND}
    gs.zones.hand = [fetch]
    with contextlib.redirect_stdout(io.StringIO()):
        assert gs.play_land(fetch) and fetch in gs.zones.graveyard
        assert gs.play_land(fetch) and fetch in gs.zones.graveyard     # second play, same turn
        assert not gs.play_land(fetch)                                  # no third
    assert gs.zones.count_lands_in_play() == 2


def test_a_conditional_graveyard_permission_is_not_granted():
    siege = _permanent("Glacierwood Siege", "* Sultai - You may play lands from your graveyard.")
    desert = _permanent("Hazezon, Shaper of Sand", "You may play Desert lands from your graveyard.")
    gs = _gs(siege, desert, lands_in_hand=0)
    gs.zones.graveyard = [_forest()]
    assert not gs.lands_from_graveyard() and _play_gy(gs) == 0


def test_the_old_flag_still_works():
    gs = _gs(_permanent("Icetill Explorer", EXTRA_ONE))
    gs.land_played = True                # an APL that moved a land itself
    assert _play_all(gs) == 0
    gs.land_played = False
    assert _play_all(gs) == 2


def test_a_match_turn_keeps_the_count_between_its_two_main_phases():
    from apl.match_apl import MatchAPL
    from engine.match_runner import (TwoPlayerGameState, _run_post_combat_phase,
                                     _simple_play_turn)

    class EveryLand(MatchAPL):
        def keep(self, hand, mulligans, on_play):
            return True

        def bottom(self, hand, n):
            return []

        def main_phase(self, gs):
            _play_all(gs)

        def main_phase_match(self, gs, opponent):
            _play_all(gs)

        def main_phase2(self, gs):
            _play_all(gs)

    for permanents, expected in (([], 1), ([_permanent("Icetill Explorer", EXTRA_ONE)], 2)):
        with contextlib.redirect_stdout(io.StringIO()):
            gs = TwoPlayerGameState([], [])
            gs.turn = 3
            gs.bf_a = list(permanents)
            gs.hand_a = [_forest() for _ in range(6)]
            apl = gs.apl_a = gs.apl_b = EveryLand()
            _simple_play_turn(gs, "a", apl)
            _run_post_combat_phase(gs, "a", apl)
        lands = sum(1 for c in gs.bf_a if c.is_land())
        assert lands == expected and gs.lands_played_a == expected, (lands, gs.lands_played_a)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_land_plays: OK")
