"""Kaito, Bane of Nightmares is a creature only during his controller's turn,
so he attacks but never blocks (#140). The sim keeps him a 3/4 at all times."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.match_runner import _can_block, _can_fight


def _creature(name):
    c = Card(name=name, mana_cost="", cmc=4, type_line="Creature - Ninja",
             oracle_text="", power="3", toughness="4", colors=[])
    c.tags.add(Tag.CREATURE)
    return c


def test_kaito_attacks_but_does_not_block():
    kaito = Card(name="Kaito, Bane of Nightmares", mana_cost="{2}{U}{B}", cmc=4,
                 type_line="Legendary Planeswalker - Kaito", oracle_text="",
                 power=None, toughness=None, colors=[])
    from engine.card_handlers_verified import _kaito_bane_etb

    class GS:                                   # the handler only logs and
        def _log(self, *_): pass                # looks for Tinybones
        class zones: battlefield = []
    _kaito_bane_etb(GS(), kaito)
    assert _can_fight(kaito), "he still attacks on his own turn"
    assert not _can_block(kaito)


def test_ordinary_creatures_still_block():
    assert _can_block(_creature("Grizzly Bears"))


def test_default_pilot_never_offers_kaito_as_a_blocker():
    import inspect
    from apl import match_apl
    from engine import match_engine
    assert "_can_block(c)" in inspect.getsource(match_apl.MatchAPL.declare_blockers)
    assert "_can_block(b)" in inspect.getsource(match_engine)


if __name__ == "__main__":
    test_kaito_attacks_but_does_not_block()
    test_ordinary_creatures_still_block()
    test_default_pilot_never_offers_kaito_as_a_blocker()
    print("ok")
