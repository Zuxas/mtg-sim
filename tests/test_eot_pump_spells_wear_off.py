"""Until-end-of-turn pump spells must wear off at the cleanup step, not stick
permanently. These handlers used to bump .counters directly (bypassing
_pump_eot), so the buff never came back off and inflated the clock -- the same
class as Mutagenic Growth (issue #260). Run:
python tests/test_eot_pump_spells_wear_off.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
from engine.card_handlers_verified import (
    _full_bore_spell, _might_of_old_krosa_spell, _bridgeworks_battle_spell,
    _battlefield_improvisation_spell, _turn_inside_out_spell, _dreadmaws_ire_spell,
    _overprotect_spell, _wild_ride_spell, _might_of_the_meek_spell,
)


def _creature(name, power=3, toughness=3):
    c = Card(name=name, mana_cost="{G}", cmc=1, type_line="Creature",
             power=power, toughness=toughness, tags={Tag.CREATURE})
    c.summoning_sickness = False
    c.tapped = False
    return c


# Handlers whose whole P/T effect is a single-target "+N/+N until end of turn".
UNCONDITIONAL = [
    _full_bore_spell, _might_of_old_krosa_spell, _bridgeworks_battle_spell,
    _battlefield_improvisation_spell, _turn_inside_out_spell, _dreadmaws_ire_spell,
    _overprotect_spell, _wild_ride_spell,
]


def test_each_pump_lands_then_wears_off():
    for handler in UNCONDITIONAL:
        gs = GameState([])
        bear = _creature("Target Bear")
        gs.zones.battlefield.append(bear)
        base = bear.effective_power()

        handler(gs, None)
        assert bear.effective_power() > base, (handler.__name__, bear.effective_power())
        assert getattr(bear, "_pump_until_eot", 0) > 0, handler.__name__

        gs._cleanup_step()
        assert bear.effective_power() == base, (handler.__name__, bear.effective_power())
        assert getattr(bear, "_pump_until_eot", 0) == 0, handler.__name__


def test_might_of_the_meek_mouse_bonus_wears_off():
    # +1/+0 only if you control a Mouse; the pump must still wear off.
    gs = GameState([])
    gs.zones.library.append(_creature("Dummy Draw", 1, 1))  # handler draws a card
    target = _creature("Big Hero", 3, 3)
    mouse = _creature("Mouse Token", 1, 1)
    mouse.type_line = "Creature - Mouse"
    gs.zones.battlefield += [target, mouse]
    base = target.effective_power()

    _might_of_the_meek_spell(gs, None)
    assert target.effective_power() == base + 1, target.effective_power()
    assert getattr(target, "_pump_until_eot", 0) == 1

    gs._cleanup_step()
    assert target.effective_power() == base, target.effective_power()
    assert getattr(target, "_pump_until_eot", 0) == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
