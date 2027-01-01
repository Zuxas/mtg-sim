"""A game position as plain data: write one out of a running game, or build a game that can
be played on from one (docs/PILOT-GAPS.md E1-E3: practice, replay review, live advice all
start from "here is the position, play on").

A position is the START of a player's turn:

    {"turn": 4, "to_play": "b", "on_play": true,
     "a": {"life": 17, "hand": [card...], "library": [...], "battlefield": [...],
           "graveyard": [...], "exile": [...]},
     "b": {...}}

A card is {"name": ...} plus, outside hand and library, what it currently is (type line, power,
toughness, text, cost: a token or a flipped card is not in the card database under that
name) and its state (tapped, summoning_sickness, counters, turn_entered, ...).

ponytail: what a pilot remembers between turns (a revolt flag, a counter it keeps) is not
in a position; a loaded game starts both pilots fresh. Add a per-pilot export when a
pilot's memory is shown to matter.
"""
import contextlib
import io

from data.card import Card

ZONES = ("hand", "library", "battlefield", "graveyard", "exile")
_STATE = ("tapped", "summoning_sickness", "counters", "turn_entered", "time_counters",
          "loyalty", "lore_counters", "is_transformed")
_FACE = ("mana_cost", "cmc", "type_line", "oracle_text", "power", "toughness")


def _card_out(c, full):
    d = {"name": c.name}
    if full:
        for k in _FACE:
            d[k] = getattr(c, k)
        for k in _STATE:
            v = getattr(c, k, 0)
            if v:
                d[k] = v
    return d


def export_position(run) -> dict:
    """The position `run` stands at (the start of run.pending[0]'s turn)."""
    pos = {"turn": run.turn, "to_play": run.pending[0], "on_play": run.on_play}
    for seat, gs in (("a", run.mgs.gs_a), ("b", run.mgs.gs_b)):
        pos[seat] = {"life": gs.life}
        for z in ZONES:
            # Hand and library are cards as printed; everywhere else a card can be a token
            # or changed (a flipped card, counters), so it is written out in full.
            pos[seat][z] = [_card_out(c, z not in ("hand", "library")) for c in getattr(gs.zones, z)]
    return pos


def _cards_in(entries, zone="", strict=True, skipped=None):
    """Card objects for a list of position cards, in order. Not strict: a card the
    database does not know and the position does not describe (a token named in a replay)
    becomes a 1/1 token on the battlefield and is left out anywhere else; its name is
    added to `skipped`."""
    from data.deck import load_deck_from_text
    names = sorted({e["name"] for e in entries})
    known = {}
    if names:
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                main, _ = load_deck_from_text("\n".join("1 %s" % n for n in names))
            except Exception:
                main = []
        known = {c.name: c for c in main}
    out = []
    import copy
    for e in entries:
        base = known.get(e["name"])
        if base is not None:
            c = copy.copy(base)
            c.tags = set(base.tags)
        elif "type_line" in e:
            c = Card(name=e["name"], mana_cost=e.get("mana_cost") or "", cmc=e.get("cmc") or 0,
                     type_line=e["type_line"], oracle_text=e.get("oracle_text") or "",
                     power=e.get("power"), toughness=e.get("toughness"), colors=[])
        elif strict:
            raise ValueError("unknown card %r: give its type_line, power and toughness" % e["name"])
        else:
            if skipped is not None:
                skipped.append(e["name"])
            if zone != "battlefield":
                continue
            # ponytail: size unknown, so 1/1. Carry token sizes in the replay data to fix.
            c = Card(name=e["name"], mana_cost="", cmc=0, type_line="Token Creature",
                     oracle_text="", power="1", toughness="1", colors=[])
        if "type_line" in e:                       # what it is right now
            changed = any(getattr(c, k) != e.get(k, getattr(c, k)) for k in _FACE)
            for k in _FACE:
                if k in e:
                    setattr(c, k, e[k])
            if changed:
                c.tags.clear()
                c._auto_tag()
        for k in _STATE:
            if k in e:
                setattr(c, k, e[k])
        out.append(c)
    return out


def load_position(pos: dict, apl_a, apl_b, max_turns: int = 40, seed: int = 0,
                  strict: bool = True, skipped: list = None):
    """A MatchRun standing at `pos`; continue_match(run) plays it on. See _cards_in for
    `strict` and `skipped`."""
    from engine.match_engine import MatchRun, _reset_apl
    from engine.match_state import MatchGameState
    zones = {s: {z: _cards_in(pos[s][z], z, strict, skipped) for z in ZONES} for s in ("a", "b")}
    decks = {s: [c for z in ZONES for c in zones[s][z]] for s in ("a", "b")}
    mgs = MatchGameState(decks["a"], decks["b"], on_play=pos["on_play"], seed=seed)
    for seat, gs in (("a", mgs.gs_a), ("b", mgs.gs_b)):
        for z in ZONES:
            setattr(gs.zones, z, zones[seat][z])
        gs.life = pos[seat]["life"]
    _reset_apl(apl_a)
    _reset_apl(apl_b)
    try:
        from sim_bridge import _infer_archetype_key as _iak
        apl_a._opp_key = _iak(getattr(apl_b, 'name', '') or '')
        apl_b._opp_key = _iak(getattr(apl_a, 'name', '') or '')
    except Exception:
        pass
    run = MatchRun(mgs, apl_a, apl_b, pos["on_play"], max_turns)
    run.turn = pos["turn"]
    order = run.order()
    run.pending = order[order.index(pos["to_play"]):]
    return run
