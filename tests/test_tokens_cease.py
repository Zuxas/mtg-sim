"""Rule 111.7: a token that leaves the battlefield ceases to exist. Dead tokens
used to stay in the graveyard list and count for delirium (#191)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.card import Card
from engine.game_state import GameState


def _card(name, type_line):
    return Card(name=name, mana_cost="", cmc=1, type_line=type_line,
                oracle_text="", power="1", toughness="1", colors=[])


def _gs():
    gs = GameState.__new__(GameState)
    from engine.zones import Zones
    gs.zones = Zones([])
    gs.revolt_this_turn = False
    return gs


def test_dead_tokens_leave_the_graveyard_and_real_cards_stay():
    gs = _gs()
    gy = gs.zones.graveyard
    bolt = _card("Lightning Bolt", "Instant")
    flagged = _card("Spirit", "Creature - Spirit"); flagged.is_token = True
    gy += [bolt, _card("Elemental Token", "Token Creature - Elemental"), flagged]
    gs._check_continuous()
    assert gs.zones.graveyard is gy, "the list is shared with the match views: edit in place"
    assert gy == [bolt]


def test_dead_tokens_do_not_count_for_delirium():
    gs = _gs()
    gs.zones.graveyard += [_card("Bolt", "Instant"), _card("Ponder", "Sorcery"),
                           _card("Island", "Land"),
                           _card("Elemental Token", "Token Creature - Elemental")]
    assert gs.card_types_in_graveyard() == 4      # before the sweep: the bug
    gs._cleanup_step()
    assert gs.card_types_in_graveyard() == 3


if __name__ == "__main__":
    test_dead_tokens_leave_the_graveyard_and_real_cards_stay()
    test_dead_tokens_do_not_count_for_delirium()
    print("ok")
