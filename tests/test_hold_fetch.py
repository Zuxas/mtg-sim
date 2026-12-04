"""A fetch land can be held on the battlefield and cracked later (#171)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card
from engine.game_state import GameState
from engine.mana import ManaPool
from engine.match_runner import _land_pool


def _land(name, type_line="Land", text=""):
    return Card(name=name, mana_cost="", cmc=0, type_line=type_line,
                oracle_text=text, power=None, toughness=None, colors=[])


def _gs(hand, library):
    gs = GameState(list(library))
    gs.zones.hand[:] = hand
    gs.zones.library[:] = library
    gs.turn = 1
    return gs


def _fetch():
    return _land("Flooded Strand", "Land",
                 "{T}, Pay 1 life, Sacrifice this land: Search your library for a "
                 "Plains or Island card, put it onto the battlefield, then shuffle.")


def test_default_still_cracks_at_once():
    fetch, island = _fetch(), _land("Island", "Basic Land - Island")
    gs = _gs([fetch], [island])
    assert gs.play_land(fetch)
    assert fetch not in gs.zones.battlefield and island in gs.zones.battlefield


def test_held_fetch_stays_untapped_and_makes_no_mana():
    fetch, island = _fetch(), _land("Island", "Basic Land - Island")
    gs = _gs([fetch], [island])
    life = gs.life
    assert gs.play_land(fetch, hold_fetch=True)
    assert fetch in gs.zones.battlefield and not fetch.tapped
    assert island in gs.zones.library and gs.life == life
    assert gs.mana_pool.total() == 0
    gs.tap_lands()
    assert not fetch.tapped and gs.mana_pool.total() == 0     # goldfish and core
    assert _land_pool(gs.zones.battlefield).total() == 0      # runner
    pool = ManaPool(); pool.add_land("Land", "Flooded Strand")
    assert pool.total() == 0


def test_crack_later_finds_the_land_pays_life_and_is_a_landfall():
    fetch, island = _fetch(), _land("Island", "Basic Land - Island")
    gs = _gs([fetch], [island])
    gs.play_land(fetch, hold_fetch=True)
    life, falls = gs.life, []
    import engine.card_effects as ce
    real = ce.on_landfall
    ce.on_landfall = lambda g: falls.append(1)
    try:
        assert gs.crack_fetch(fetch)
    finally:
        ce.on_landfall = real
    assert island in gs.zones.battlefield and fetch in gs.zones.graveyard
    assert gs.life == life - 1 and falls == [1]
    assert not gs.crack_fetch(fetch)                          # already gone


def test_cracking_with_nothing_to_find_still_costs_the_land_and_the_life():
    fetch = _fetch()
    gs = _gs([fetch], [_land("Mountain", "Basic Land - Mountain")])   # not a Plains or Island
    gs.play_land(fetch, hold_fetch=True)
    life = gs.life
    gs.revolt_this_turn = False
    assert gs.crack_fetch(fetch)
    assert fetch in gs.zones.graveyard and gs.life == life - 1
    assert gs.revolt_this_turn                       # set as the land leaves
    assert [c.name for c in gs.zones.battlefield] == []


def test_automatic_crack_leaves_a_dead_fetch_in_play_and_it_makes_no_mana():
    fetch = _fetch()
    gs = _gs([fetch], [_land("Mountain", "Basic Land - Mountain")])
    life = gs.life
    gs.play_land(fetch)
    assert fetch in gs.zones.battlefield and gs.life == life
    gs.tap_lands()
    assert gs.mana_pool.total() == 0                 # used to be one mana of any colour


def test_cannot_pay_life_you_do_not_have_and_one_life_is_spendable():
    fetch, island = _fetch(), _land("Island", "Basic Land - Island")
    gs = _gs([fetch], [island])
    gs.play_land(fetch, hold_fetch=True)
    gs.life = 0
    assert not gs.crack_fetch(fetch) and fetch in gs.zones.battlefield
    gs.life = 1
    assert gs.crack_fetch(fetch) and gs.life == 0

    passage = _land("Fabled Passage", "Land", "{T}, Sacrifice this land: Search your "
                    "library for a basic land card, put it onto the battlefield tapped.")
    gs2 = _gs([passage], [_land("Island", "Basic Land - Island")])
    gs2.play_land(passage, hold_fetch=True)
    gs2.life = 0
    assert gs2.crack_fetch(passage) and gs2.life == 0   # no life in its cost


def test_a_tapped_fetch_cannot_be_cracked():
    fetch, island = _fetch(), _land("Island", "Basic Land - Island")
    gs = _gs([fetch], [island])
    gs.play_land(fetch, hold_fetch=True)
    fetch.tapped = True
    assert not gs.crack_fetch(fetch)
    assert fetch in gs.zones.battlefield


if __name__ == "__main__":
    test_default_still_cracks_at_once()
    test_held_fetch_stays_untapped_and_makes_no_mana()
    test_crack_later_finds_the_land_pays_life_and_is_a_landfall()
    test_cracking_with_nothing_to_find_still_costs_the_land_and_the_life()
    test_automatic_crack_leaves_a_dead_fetch_in_play_and_it_makes_no_mana()
    test_cannot_pay_life_you_do_not_have_and_one_life_is_spendable()
    test_a_tapped_fetch_cannot_be_cracked()
    print("ok")
