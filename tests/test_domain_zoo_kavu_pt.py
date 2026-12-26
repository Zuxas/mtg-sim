"""Territorial Kavu's power and toughness are each equal to the number of basic
land types among lands you control -- a characteristic-defining ability that
updates continuously. DomainZooMatchAPL set the Kavu's P/T once at cast and never
re-synced, so a Kavu cast at domain 2 stayed 2/2 even after a third basic land
type came down. _update_domain now keeps every Kavu in play sized to the current
domain. Run: python tests/test_domain_zoo_kavu_pt.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
from engine.match_state import safe_power, safe_toughness
from apl.domain_zoo_match import DomainZooMatchAPL, KAVU


def _land(basic_type):
    return Card(name=basic_type, mana_cost="", cmc=0,
                type_line="Basic Land - " + basic_type, tags={Tag.LAND})


def _kavu():
    c = Card(name=KAVU, mana_cost="{R}{G}", cmc=2, type_line="Creature - Kavu",
             power="1", toughness="1", tags={Tag.CREATURE})
    c.summoning_sickness = False
    return c


def test_kavu_tracks_domain_as_land_types_are_added():
    gs = GameState([])
    kavu = _kavu()
    gs.zones.battlefield += [kavu, _land("Mountain"), _land("Forest")]
    apl = DomainZooMatchAPL()

    apl._update_domain(gs)
    assert safe_power(kavu) == 2, safe_power(kavu)
    assert safe_toughness(kavu) == 2, safe_toughness(kavu)

    # A third basic land type enters -> the Kavu must grow to 3/3.
    gs.zones.battlefield.append(_land("Plains"))
    apl._update_domain(gs)
    assert safe_power(kavu) == 3, safe_power(kavu)
    assert safe_toughness(kavu) == 3, safe_toughness(kavu)


def test_kavu_floor_is_one():
    gs = GameState([])
    kavu = _kavu()
    gs.zones.battlefield.append(kavu)  # no lands -> domain 0
    DomainZooMatchAPL()._update_domain(gs)
    assert safe_power(kavu) == 1, safe_power(kavu)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
