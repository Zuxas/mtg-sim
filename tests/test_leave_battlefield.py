"""engine.zones.leave_battlefield: the one way off the battlefield (#191)."""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card
from engine.game_state import GameState
from engine.zones import Zones, leave_battlefield

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _card(name, type_line="Creature - Bear"):
    return Card(name=name, mana_cost="", cmc=2, type_line=type_line,
                oracle_text="", power="2", toughness="2", colors=[])


def _gs(*cards):
    gs = GameState.__new__(GameState)
    gs.zones = Zones([])
    gs.zones.battlefield.extend(cards)
    gs.revolt_this_turn = False
    return gs


def test_card_goes_to_the_named_zone_and_revolt_is_set():
    bear, wall, djinn = _card("Bear"), _card("Wall"), _card("Djinn")
    gs = _gs(bear, wall, djinn)
    leave_battlefield(gs, bear)
    leave_battlefield(gs, wall, "exile")
    leave_battlefield(gs, djinn, "hand")
    assert gs.zones.battlefield == []
    assert (gs.zones.graveyard, gs.zones.exile, gs.zones.hand) == ([bear], [wall], [djinn])
    assert gs.revolt_this_turn


def test_token_ceases_to_exist_at_once():
    token = _card("Elemental Token", "Token Creature - Elemental")
    gs = _gs(token)
    leave_battlefield(gs, token)
    assert gs.zones.battlefield == [] and gs.zones.graveyard == []
    assert gs.revolt_this_turn          # a token leaving still counts for revolt


def test_the_exact_card_leaves_not_one_with_the_same_name():
    first, second = _card("Ocelot Pride"), _card("Ocelot Pride")
    gs = _gs(first, second)
    leave_battlefield(gs, second)
    assert gs.zones.battlefield == [first] and gs.zones.battlefield[0] is first
    assert gs.zones.graveyard[0] is second


def test_living_end_does_not_bring_sacrificed_tokens_back():
    """The one handler that reads the graveyard right after a mass sacrifice."""
    from engine.card_handlers_verified import SPELL_EFFECTS
    token = _card("Elemental Token", "Token Creature - Elemental")
    bear = _card("Bear")
    from data.card import Tag
    token.tags.add(Tag.CREATURE); bear.tags.add(Tag.CREATURE)
    gs = _gs(token, bear)
    for c in list(gs.zones.battlefield):
        leave_battlefield(gs, c)
    back = [c for c in gs.zones.graveyard if c.has(Tag.CREATURE)]
    assert back == [bear]
    assert "Living End" in SPELL_EFFECTS


def test_library_front_and_end():
    top, bottom = _card("Top"), _card("Bottom")
    gs = _gs(top, bottom)
    gs.zones.library[:] = [_card("Middle")]
    leave_battlefield(gs, bottom, "library")
    leave_battlefield(gs, top, "library", at=0)
    assert [c.name for c in gs.zones.library] == ["Top", "Middle", "Bottom"]


def test_handlers_only_remove_by_hand_for_control_changes():
    """What is left in the handlers is not a permanent leaving the battlefield:
    nine steals and one donation (it moves to the other battlefield) and one
    land that turns into a creature. Shrink-only."""
    src = open(os.path.join(ROOT, "engine", "card_handlers_verified.py"),
               encoding="utf-8").read()
    assert src.count("battlefield.remove(") <= 11


def test_flickering_a_token_removes_it_without_an_error():
    """Ephemerate on a token: it is exiled, ceases to exist, and does not
    return. The handler used to raise ValueError looking for it in exile."""
    from data.card import Tag
    from engine.card_handlers_verified import SPELL_EFFECTS
    token = _card("Elemental Token", "Token Creature - Elemental")
    token.tags.add(Tag.CREATURE)
    gs = _gs(token)
    gs.turn = 3
    gs._log = lambda *_: None
    SPELL_EFFECTS["Ephemerate"](gs, _card("Ephemerate", "Instant"))
    assert gs.zones.battlefield == [] and gs.zones.exile == []


def test_flickering_a_real_creature_still_returns_it():
    from data.card import Tag
    from engine.card_handlers_verified import SPELL_EFFECTS
    bear = _card("Bear"); bear.tags.add(Tag.CREATURE)
    gs = _gs(bear)
    gs.turn = 3
    gs._log = lambda *_: None
    SPELL_EFFECTS["Ephemerate"](gs, _card("Ephemerate", "Instant"))
    assert gs.zones.battlefield == [bear] and gs.zones.exile == []


def test_owner_without_the_hook_still_works():
    class Bare:                          # match views and test doubles
        zones = Zones([])
    bear = _card("Bear")
    Bare.zones.battlefield.append(bear)
    leave_battlefield(Bare, bear)
    assert Bare.zones.graveyard == [bear]


def test_engine_has_no_hand_written_remove_then_append_pair():
    """The pattern this replaced must not come back in engine/ (shrink-only)."""
    pair = re.compile(r"\.zones\.battlefield\.remove\((\w+)\)\n\s*[\w.]+\.zones\."
                      r"(graveyard|exile|hand)\.append\(\1\)")
    found = []
    for name in sorted(os.listdir(os.path.join(ROOT, "engine"))):
        if name.endswith(".py"):
            src = open(os.path.join(ROOT, "engine", name), encoding="utf-8").read()
            found += [f"engine/{name}"] * len(pair.findall(src))
    assert not found, found


if __name__ == "__main__":
    test_card_goes_to_the_named_zone_and_revolt_is_set()
    test_token_ceases_to_exist_at_once()
    test_the_exact_card_leaves_not_one_with_the_same_name()
    test_living_end_does_not_bring_sacrificed_tokens_back()
    test_library_front_and_end()
    test_handlers_only_remove_by_hand_for_control_changes()
    test_flickering_a_token_removes_it_without_an_error()
    test_flickering_a_real_creature_still_returns_it()
    test_owner_without_the_hook_still_works()
    test_engine_has_no_hand_written_remove_then_append_pair()
    print("ok")
