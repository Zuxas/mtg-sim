"""The reprint review gate in scripts/build_standard_handlers.py (#112).

The gate used to run before the build looked for a hand-written handler, so
every Standard reprint whose newest printing is in a non-Standard product was
reported "[!REP UNREVIEWED]" -- Opt, Evolving Wilds -- even though a
hand-written handler or the land code already covered it. The gate now blocks
only the auto-handler itself.

Runs the build on a small fixed oracle fixture in a temp dir
(MTG_HANDLER_BUILD_ROOT), so it needs no bulk data and never writes the
checkout's generated files. Checks the warning and the generated module
independently: deleting the gate makes the unreviewed cards vanish from the
warning AND show up in the generated handlers, which fails here.

Run: python tests/test_rep_reprint_gate.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _think_twice_draws_one():
    import contextlib
    import io
    from data.card import Card
    from engine.card_effects import SPELL_EFFECTS
    from engine.game_state import GameState
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
        gs.zones.library = [Card(name="Island", mana_cost="", cmc=0, type_line="Basic Land - Island")
                            for _ in range(3)]
        gs.zones.hand = []
        SPELL_EFFECTS["Think Twice"](gs, Card(name="Think Twice", mana_cost="{1}{U}", cmc=2,
                                               type_line="Instant"))
    assert len(gs.zones.hand) == 1 and len(gs.zones.library) == 2, (gs.zones.hand, gs.zones.library)


def _rep(name, type_line, oracle):
    """A Standard-legal card whose newest printing is in a Commander product -> 'rep' bucket."""
    return {"name": name, "type_line": type_line, "oracle_text": oracle, "set": "cmm",
            "set_type": "commander", "legalities": {"standard": "legal"}}


UNREVIEWED_SPELL = "Gatecrash, Test Draw"     # comma in the name: warning must not split it
UNREVIEWED_ETB = "Test Gatekeeper"
FIXTURE = [
    _rep("Murder", "Instant", "Destroy target creature."),               # REP_REVIEWED -> emitted
    _rep(UNREVIEWED_SPELL, "Instant", "Draw two cards."),                # parseable, unreviewed
    _rep(UNREVIEWED_ETB, "Creature - Human", "When this creature enters, draw a card."),
    _rep("Opt", "Instant", "Scry 1.\nDraw a card."),                     # hand-written handler
    _rep("Evolving Wilds", "Land", "{T}, Sacrifice Evolving Wilds: Search your library for a "
         "basic land card, put it onto the battlefield tapped, then shuffle."),
    _rep("Test Flier", "Creature - Bird", "Flying"),                     # keyword only
]


def _build(tmp):
    os.makedirs(os.path.join(tmp, "data", "rules_reference"))
    os.makedirs(os.path.join(tmp, "engine"))
    with open(os.path.join(tmp, "data", "rules_reference", "scryfall_oracle_cards.json"), "w",
              encoding="utf-8") as f:
        json.dump(FIXTURE, f)
    out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_standard_handlers.py")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=300, cwd=tmp, env={**os.environ, "MTG_HANDLER_BUILD_ROOT": tmp})
    assert out.returncode == 0, out.stderr[-2000:]
    with open(os.path.join(tmp, "engine", "standard_auto_handlers.py"), encoding="utf-8") as f:
        generated = f.read()
    m = re.search(r"\[!REP UNREVIEWED\] (\d+) .*?: (.*)$", out.stdout, re.M)
    warned = m.group(2).split("; ") if m else []
    if m:
        assert int(m.group(1)) == len(warned), "warning must list the whole backlog"
    return set(warned), generated


_think_twice_draws_one()

with tempfile.TemporaryDirectory() as tmp:
    warned, generated = _build(tmp)


def emitted(name):
    return f"    {json.dumps(name)}:" in generated


assert warned == {UNREVIEWED_SPELL, UNREVIEWED_ETB}, sorted(warned)
assert not emitted(UNREVIEWED_SPELL) and not emitted(UNREVIEWED_ETB), "unreviewed reprint got a handler"
assert emitted("Murder"), "reviewed reprint must still get its auto-handler"
for covered in ("Opt", "Evolving Wilds", "Test Flier"):
    assert not emitted(covered), covered
print("test_rep_reprint_gate: OK")
