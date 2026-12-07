"""#131: split cards and rooms are named "A // B"; their handlers must be keyed
that way. Arena names are mapped to the paper name by the loader, so a handler
under an Arena name never fires. And no handler exists for the two made-up
card names.

The registry checks need no Scryfall dump. The loader-to-dispatch checks do
(a decklist may write "Wear / Tear"; the loader must hand the engine
"Wear // Tear") and are skipped without it.

Run: python tests/test_split_card_handlers.py
"""
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine.card_effects import ETB_EFFECTS, SPELL_EFFECTS, on_etb, on_spell_resolve  # noqa: E402
import engine.card_handlers_verified  # noqa: E402,F401  (registers its handlers)
from data.deck import ARENA_NAMES  # noqa: E402

DUMP = os.path.join(ROOT, "data", "rules_reference", "scryfall_oracle_cards.json")


def test_split_cards_resolve_under_the_loader_name():
    for name in ("Fire // Ice", "Dead // Gone", "Push // Pull"):
        assert name in SPELL_EFFECTS, name
    for name in ("Mirror Room // Fractured Realm",
                 "Dollmaker's Shop // Porcelain Gallery"):
        assert name in ETB_EFFECTS, name
    # Push // Pull is a sorcery: cast_spell calls on_spell_resolve, never on_etb.
    assert "Push // Pull" not in ETB_EFFECTS


def test_no_single_slash_keys():
    bad = [k for t in (ETB_EFFECTS, SPELL_EFFECTS) for k in t
           if " / " in k and " // " not in k]
    assert not bad, f"split cards are 'A // B', never 'A / B': {bad}"


def test_no_arena_name_keys():
    bad = [k for t in (ETB_EFFECTS, SPELL_EFFECTS) for k in t if k in ARENA_NAMES]
    assert not bad, f"the deck loader renames these to the paper name: {bad}"


def test_no_handler_for_made_up_cards():
    for name in ("Abrupt Inquiry", "Kinetic Hellion"):
        assert name not in ETB_EFFECTS and name not in SPELL_EFFECTS, name


# ── loader -> dispatch (needs the dump) ────────────────────────────

def _load(*names):
    from data.deck import load_deck_from_text
    main, _ = load_deck_from_text("\n".join(f"1 {n}" for n in names))
    return {c.name: c for c in main}


def _games():
    from engine.game_state import GameState
    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    gs._match_opp, opp._match_opp = opp, gs
    return gs, opp


def test_loader_canonicalizes_single_slash_names():
    cards = _load("Fire / Ice", "Surgical Suite / Hospital Room", "Wear / Tear",
                  "Push // Pull", "Fire", "Memnite")
    for name in ("Fire // Ice", "Surgical Suite // Hospital Room", "Wear // Tear",
                 "Push // Pull", "Memnite"):
        assert name in cards, (name, sorted(cards))
    # A lone face name is not rewritten to the joined name.
    assert "Fire" in cards, sorted(cards)


def test_single_slash_spell_dispatches():
    cards = _load("Fire / Ice", "Memnite")
    gs, _ = _games()
    gs.zones.library = [copy.copy(cards["Memnite"]) for _ in range(3)]
    gs.zones.hand = []
    on_spell_resolve(gs, copy.copy(cards["Fire // Ice"]))
    assert len(gs.zones.hand) == 1, "Fire / Ice from a decklist did not draw"


def test_single_slash_room_dispatches():
    cards = _load("Surgical Suite / Hospital Room", "Memnite")
    gs, _ = _games()
    gs.zones.graveyard = [copy.copy(cards["Memnite"])]
    on_etb(gs, copy.copy(cards["Surgical Suite // Hospital Room"]))
    assert any(c.name == "Memnite" for c in gs.zones.battlefield), \
        "Surgical Suite / Hospital Room from a decklist did not reanimate"


def test_loader_keeps_partial_names_as_written():
    # A partial name still resolves (CardDB prefix match) but is not
    # rewritten to the joined name, so it does not pick up its handler.
    cards = _load("Surgical Suite / Hospital")
    assert "Surgical Suite / Hospital" in cards, sorted(cards)


def _cast_push(opp_creatures, **pool):
    """Cast a loaded Push // Pull through GameState.cast_spell with `pool`."""
    cards = _load("Push // Pull", "Grizzly Bears", "Memnite")
    gs, opp = _games()
    push = copy.deepcopy(cards["Push // Pull"])
    gs.zones.hand = [push]
    for k, v in pool.items():
        setattr(gs.mana_pool, k, v)
    board = []
    for base, tapped, tag in opp_creatures:
        c = copy.deepcopy(cards[base])
        c.tapped = tapped
        if tag and tag.startswith("Protection from"):  # KWTag values are plain str
            from engine.keywords import KWTag
            c.oracle_text, c.tags = tag, set(c.tags) | {KWTag.PROTECTION}
        elif tag:
            c.tags.add(tag)
        board.append(c)
    opp.zones.battlefield = board
    return gs, opp, push, gs.cast_spell(push)


def test_push_costs_push_and_keeps_joined_identity():
    for color in ("W", "B"):
        gs, opp, push, ok = _cast_push([("Grizzly Bears", True, None)], **{color: 2})
        assert ok, f"Push not castable off two {color}"
        assert getattr(gs.mana_pool, color) == 0, "Push should cost exactly 2"
        assert push in gs.zones.graveyard and push not in gs.zones.hand
        assert opp.zones.battlefield == [], [c.name for c in opp.zones.battlefield]
    assert push.name == "Push // Pull" and push.cmc == 8, (push.name, push.cmc)
    _, _, _, ok = _cast_push([], W=1)
    assert not ok, "Push cast off one mana"


def test_push_skips_protected_creatures():
    from engine.keywords import KWTag
    for tag in (KWTag.HEXPROOF, KWTag.INDESTRUCTIBLE):
        _, opp, _, ok = _cast_push([("Grizzly Bears", True, tag),
                                    ("Memnite", True, None),
                                    ("Grizzly Bears", False, None)], W=2)
        assert ok
        left = sorted((c.name, c.tapped) for c in opp.zones.battlefield)
        # The protected 2/2 and the untapped 2/2 live; the legal 1/1 dies.
        assert left == [("Grizzly Bears", False), ("Grizzly Bears", True)], (tag, left)


def test_push_protection_uses_push_colors():
    # Push is white and black; the joined card is also red.
    for prot, survives in (("Protection from red", False),
                           ("Protection from white", True),
                           ("Protection from black", True)):
        _, opp, _, ok = _cast_push([("Grizzly Bears", True, prot),
                                    ("Memnite", True, None)], W=2)
        assert ok
        left = sorted(c.name for c in opp.zones.battlefield)
        want = ["Grizzly Bears"] if survives else ["Memnite"]
        assert left == want, (prot, left)


def test_swap_accepts_the_decklist_spelling():
    from api.sim_api import swap_cards
    from data.deck import load_deck_from_text
    deck, _ = load_deck_from_text("1 Wear / Tear\n1 Memnite")
    for out in ("Wear / Tear", "Wear // Tear", "wear // tear"):
        variant = swap_cards(deck, out, "Memnite")
        assert sorted(c.name for c in variant) == ["Memnite", "Memnite"], out
    try:
        swap_cards(deck, "Wear", "Memnite")
    except ValueError:
        pass
    else:
        raise AssertionError("a lone face name swapped out the joined card")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if not (name.startswith("test_") and callable(fn)):
            continue
        if name.startswith(("test_loader", "test_single", "test_push_", "test_swap")) and not os.path.exists(DUMP):
            print(f"SKIP {name}: no Scryfall dump (run scripts/fetch_scryfall_bulk.sh)")
            continue
        fn()
        print(f"PASS {name}")
