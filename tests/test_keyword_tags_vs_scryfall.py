"""Keyword tagging guard (#140): a creature must not carry a combat keyword that
Scryfall does not list for it, except APPROXIMATED_CONDITIONAL. Catches a new "tagged a keyword from any
text that mentions it" regression. Run: python tests/test_keyword_tags_vs_scryfall.py"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.card_db import CardDB
from engine.keywords import KWTag, APPROXIMATED_CONDITIONAL, SCRYFALL_OMITS
from data.deck import load_deck_from_file

# KWTag abilities whose names are Scryfall keyword names (so a Scryfall lookup
# can confirm them). Role/ETB tags are not Scryfall keywords and are excluded.
_SCRYFALL_NAMED = {
    KWTag.FLYING, KWTag.REACH, KWTag.MENACE, KWTag.TRAMPLE, KWTag.SHADOW,
    KWTag.FEAR, KWTag.INTIMIDATE, KWTag.FIRST_STRIKE, KWTag.DOUBLE_STRIKE,
    KWTag.DEATHTOUCH, KWTag.LIFELINK, KWTag.VIGILANCE, KWTag.HASTE,
    KWTag.DEFENDER, KWTag.INDESTRUCTIBLE, KWTag.HEXPROOF, KWTag.WARD,
    KWTag.PROTECTION, KWTag.SHROUD, KWTag.FLASH, KWTag.PROWESS,
    KWTag.UNDYING, KWTag.PERSIST, KWTag.DREDGE,
}


def _norm(tag):
    # KWTag.FIRST_STRIKE == "first_strike"; Scryfall says "First strike".
    return str(tag).replace("_", " ").lower()


def _distinct_cards():
    seen, failed = {}, {}
    files = glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "decks", "**", "*.txt"), recursive=True)
    for f in files:
        try:
            main, sb = load_deck_from_file(f)
        except Exception as e:
            failed[os.path.basename(f)] = f"{type(e).__name__}: {e}"
            continue
        for c in list(main) + list(sb):
            seen.setdefault(c.name, c)
    # A missing bulk file or a broken loader must fail, not pass on nothing.
    assert not failed, f"{len(failed)} deck(s) failed to load: {dict(list(failed.items())[:5])}"
    assert len(seen) > 500, f"audited only {len(seen)} distinct cards from {len(files)} decks"
    return seen


def _mistags():
    db = CardDB()
    out = {}
    for name, c in _distinct_cards().items():
        tagged = {_norm(t) for t in getattr(c, "tags", set()) if t in _SCRYFALL_NAMED}
        scry = {k.lower() for k in db.keywords(name)}
        extra = {t for t in tagged - scry if not any(k.startswith(t + " ") for k in scry)}
        if extra:
            out[name] = extra
    return out


def test_no_creature_is_tagged_a_keyword_scryfall_denies():
    # Only the documented approximations (APPROXIMATED_CONDITIONAL), each with
    # exactly its approximated keyword.
    want = {n: {_norm(t)} for n, t in APPROXIMATED_CONDITIONAL.items()}
    got = _mistags()
    # SCRYFALL_OMITS: static protection Scryfall does not list; allowed, not
    # required (most of them are in no deck).
    allowed = {**want, **{n: {_norm(t)} for n, t in SCRYFALL_OMITS.items()}}
    unexpected = {n: sorted(v) for n, v in got.items() if v != allowed.get(n)}
    assert not unexpected, (
        f"creatures tagged a combat keyword Scryfall does not list (#140): {unexpected}")
    stale = [n for n in want if n not in got]
    assert not stale, f"not in any deck or no longer mistagged; re-check: {stale}"


def test_real_oracle_conditional_grants_are_not_keywords():
    # Text parser alone (no Scryfall metadata) and the combat fallback (#140 review)
    from data.card import Card
    from engine.keywords import get_keywords
    from engine.match_state import has_keyword
    db = CardDB()
    for name, kw in (("Hellkite Hatchling", "flying"), ("Hellkite Hatchling", "trample"),
                     ("Guardian of the Ages", "trample")) + ACTIVATED_OR_UNLESS:
        c = Card(name=name, mana_cost="", cmc=0, type_line=db.type_line(name),
                 oracle_text=db.oracle_text(name), power="1", toughness="1", colors=[])
        assert c.oracle_text, f"{name} not in the local Oracle data"
        assert kw.replace(" ", "_") not in get_keywords(c), (name, kw)
        assert not has_keyword(c, kw), (name, kw)


ACTIVATED_OR_UNLESS = (("Werewolf Pack Leader", "trample"), ("Turtle-Duck", "trample"),
                       ("Tromokratis", "hexproof"), ("Alms Beast", "lifelink"))


def test_scryfall_check_holds_in_the_combat_query():
    # #140 review: deck-loaded cards (Scryfall list empty or without the
    # keyword) must not regain it through has_keyword's text fallback.
    from data.deck import load_deck_from_text
    from engine.match_state import has_keyword
    main, _ = load_deck_from_text("\n".join(f"1 {n}" for n, _ in ACTIVATED_OR_UNLESS))
    by_name = {c.name: c for c in main}
    for name, kw in ACTIVATED_OR_UNLESS:
        c = by_name[name]
        assert kw not in c.tags and not has_keyword(c, kw), (name, kw, c.tags)
        c.tags.add(kw)  # a runtime grant still counts
        assert has_keyword(c, kw), (name, kw)
        c.tags.discard(kw)
    # new text (transform) is no longer the checked text: the fallback reads it
    c = by_name["Alms Beast"]
    c.oracle_text = "This creature has lifelink."
    assert has_keyword(c, "lifelink")


def test_approximations_survive_heuristic_battlefield_entry():
    # _simple_play_turn (no APL) puts permanents straight onto the battlefield
    # without ETB handlers; the deck-load tag must still be there.
    from data.deck import load_deck_from_text
    from engine.match_runner import TwoPlayerGameState, _simple_play_turn
    names = list(APPROXIMATED_CONDITIONAL)
    main, _ = load_deck_from_text("\n".join(f"1 {n}" for n in names) + "\n10 Island")
    spells = [c for c in main if not c.is_land()]
    gs = TwoPlayerGameState(list(main), list(main), seed=1)
    gs.hand_a = spells
    gs.bf_a = [c for c in main if c.is_land()]
    _simple_play_turn(gs, "a")
    on_bf = {c.name: c for c in gs.bf_a}
    for n, tag in APPROXIMATED_CONDITIONAL.items():
        assert n in on_bf, (n, sorted(on_bf))
        assert tag in on_bf[n].tags, (n, on_bf[n].tags)


def test_static_protection_scryfall_omits_survives_deck_load():
    from data.deck import load_deck_from_text
    from engine.match_state import has_keyword
    main, _ = load_deck_from_text("1 True-Name Nemesis\n1 Order of the Stars\n1 Mirror Golem")
    by_name = {c.name: c for c in main}
    for n in ("True-Name Nemesis", "Order of the Stars"):
        assert KWTag.PROTECTION in by_name[n].tags and has_keyword(by_name[n], "protection"), n
    # not in SCRYFALL_OMITS: no protection until it imprints
    assert not has_keyword(by_name["Mirror Golem"], "protection")


def test_exception_maps_use_the_resolved_oracle_name():
    # #140 review: Card.name keeps the decklist spelling; the maps must not
    # depend on it. Every entry of both maps, lowercased.
    from data.deck import load_deck_from_text
    from engine.match_state import has_keyword
    want = {**{n: t for n, t in SCRYFALL_OMITS.items()}, **APPROXIMATED_CONDITIONAL}
    main, _ = load_deck_from_text("\n".join(f"1 {n.lower()}" for n in want))
    by_name = {c.name: c for c in main}
    for n, tag in want.items():
        c = by_name[n.lower()]
        assert tag in c.tags, (n, c.tags)
        assert has_keyword(c, tag.replace("_", " ")), (n, tag)


def test_loader_keeps_missing_metadata_distinct_from_empty():
    # Text alone yields flying. Omitted keywords = no metadata (text decides);
    # [] = Scryfall says none (veto, also in combat); ["Flying"] = agrees.
    from data.deck import load_deck_from_text
    from engine.match_state import has_keyword
    rec = {"name": "Fixture Bird", "type_line": "Creature - Bird", "oracle_text":
           "This creature has flying.", "power": "1", "toughness": "1", "cmc": 1}
    real_get = CardDB.get
    for meta, want in ((None, True), ([], False), (["Flying"], True)):
        r = dict(rec) if meta is None else dict(rec, keywords=meta)
        CardDB.get = lambda self, name, _r=r: _r if name == "Fixture Bird" else real_get(self, name)
        try:
            (c,), _ = load_deck_from_text("1 Fixture Bird")
        finally:
            CardDB.get = real_get
        assert (KWTag.FLYING in c.tags) is want, (meta, c.tags)
        assert has_keyword(c, "flying") is want, meta


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
