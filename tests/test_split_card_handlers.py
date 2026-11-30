"""#131: split cards and rooms are named "A // B" by the deck loader; their
handlers must be found. And no handler exists for the two made-up card names.

Run: python tests/test_split_card_handlers.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.card_effects import ETB_EFFECTS, SPELL_EFFECTS, _handler  # noqa: E402


def test_split_cards_resolve_under_the_loader_name():
    for name in ("Fire // Ice", "Dead // Gone"):
        assert _handler(SPELL_EFFECTS, name), name
    for name in ("Push // Pull", "Mirror Room // Fractured Realm",
                 "Dollmaker's Shop // Porcelain Gallery"):
        assert _handler(ETB_EFFECTS, name), name


def test_every_slash_key_is_reachable():
    for table in (ETB_EFFECTS, SPELL_EFFECTS):
        for key in table:
            if " / " in key and " // " not in key:
                assert _handler(table, key.replace(" / ", " // ")) is not None, key


def test_plain_names_and_misses_are_unchanged():
    assert _handler(SPELL_EFFECTS, "Lightning Bolt") is SPELL_EFFECTS.get("Lightning Bolt")
    assert _handler(SPELL_EFFECTS, "No Such Card // Either") is None


def test_no_handler_for_made_up_cards():
    for name in ("Abrupt Inquiry", "Kinetic Hellion"):
        assert name not in ETB_EFFECTS and name not in SPELL_EFFECTS, name


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
