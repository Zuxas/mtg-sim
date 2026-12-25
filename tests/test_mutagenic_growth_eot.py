"""Mutagenic Growth: "{G/P} Instant. Target creature gets +2/+2 until end of
turn." The pump must wear off in the cleanup step, not stick permanently.
Regression: the handler bumped .counters directly (bypassing _pump_eot), so the
+2/+2 never came back off and inflated the clock every later turn.
Run: python tests/test_mutagenic_growth_eot.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card, Tag
from engine.game_state import GameState
from engine.card_handlers_verified import _mutagenic_growth_spell


def _creature(name, power, toughness=2):
    c = Card(name=name, mana_cost="{G}", cmc=1, type_line="Creature",
             power=power, toughness=toughness, tags={Tag.CREATURE})
    c.summoning_sickness = False
    return c


def test_pump_lands_then_wears_off_at_cleanup():
    gs = GameState([])
    bear = _creature("Glistener Elf", 1, 1)
    gs.zones.battlefield.append(bear)
    base = bear.effective_power()

    _mutagenic_growth_spell(gs, None)
    assert bear.effective_power() == base + 2, bear.effective_power()
    assert getattr(bear, "_pump_until_eot", 0) == 2

    gs._cleanup_step()
    assert bear.effective_power() == base, bear.effective_power()
    assert getattr(bear, "_pump_until_eot", 0) == 0


def test_permanent_counter_survives_cleanup():
    # A real +1/+1 counter (no _pump_until_eot) must NOT be stripped by the
    # same cleanup step -- .counters is overloaded for both.
    gs = GameState([])
    c = _creature("Hardened Scales Bear", 2, 2)
    c.counters = 1
    gs.zones.battlefield.append(c)
    gs._cleanup_step()
    assert c.counters == 1, c.counters


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
