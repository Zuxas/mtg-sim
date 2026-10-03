"""tests/test_handlers_tag_imports.py -- no card handler references Tag/KWTag unbound.

Bug (harness IMPERFECTIONS handlers-unimported-tag-29, 2026-10-03): 30 handlers in
engine/card_handlers_verified.py used Tag with no import in scope. Each raised
NameError when it reached that line, and non-strict mode swallowed it, so the card
silently did nothing. Vibrant Outburst was fixed first (6450ac2); this test covers
the whole module so the defect class cannot come back.

Static check: for every function, Tag/KWTag must be bound by a module-level import,
an import in the function itself, or an import in an enclosing function (closure).
Run: python -m pytest tests/test_handlers_tag_imports.py -q
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

MODULES = ["engine/card_handlers_verified.py"]
NAMES = ("Tag", "KWTag")
FUNC = (ast.FunctionDef, ast.AsyncFunctionDef)


def _scope_nodes(body):
    """Nodes in this scope, not descending into nested functions/classes."""
    stack = list(body)
    while stack:
        n = stack.pop()
        if isinstance(n, FUNC + (ast.ClassDef,)):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def _bound_by_import(nodes):
    out = set()
    for n in nodes:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                out.add(a.asname or a.name.split(".")[0])
    return out


def unbound_tag_uses(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    module = _bound_by_import(_scope_nodes(tree.body))
    module |= {t.id for n in _scope_nodes(tree.body) if isinstance(n, ast.Assign)
               for t in n.targets if isinstance(t, ast.Name)}
    bad = []

    def visit(node, inherited):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, FUNC):
                avail = inherited | _bound_by_import(_scope_nodes(ch.body))
                used = {n.id for n in _scope_nodes(ch.body)
                        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
                for name in NAMES:
                    if name in used and name not in avail and name not in module:
                        bad.append(f"{ch.name} (line {ch.lineno}) uses {name}")
                visit(ch, avail)
            else:
                visit(ch, inherited)

    visit(tree, set())
    return bad


def test_no_unbound_tag_in_handlers():
    bad = []
    for rel in MODULES:
        bad += [f"{rel}: {b}" for b in unbound_tag_uses(os.path.join(ROOT, rel))]
    assert not bad, f"{len(bad)} handler(s) reference Tag/KWTag with no import:\n" + "\n".join(bad)


def test_checker_catches_the_defect():
    # guard against the checker silently passing everything
    import tempfile
    src = "def f(c):\n    return c.has(Tag.CREATURE)\n\ndef g(c):\n    from data.card import Tag\n    return Tag\n"
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as fh:
        fh.write(src)
    try:
        assert unbound_tag_uses(fh.name) == ["f (line 1) uses Tag"]
    finally:
        os.unlink(fh.name)


# --- runtime smokes ------------------------------------------------------------
import pytest  # noqa: E402


def _creature(name, power):
    from data.card import Card
    return Card(name=name, mana_cost="{1}{G}", cmc=2, type_line="Creature - Beast",
                power=str(power), toughness=str(power))


def _spell(name, type_line):
    from data.card import Card
    return Card(name=name, mana_cost="{1}{U}", cmc=2, type_line=type_line)


def test_flow_state_takes_two_with_instant_and_sorcery_in_graveyard():
    # Flow State: top 3, put one in hand -- or two if the graveyard has an instant
    # AND a sorcery. Raised NameError on its first line before the module import.
    from engine.card_handlers_verified import _SPELL_HANDLERS
    from engine.game_state import GameState
    gs = GameState([], on_play=True)
    gs.zones.graveyard = [_spell("I", "Instant"), _spell("S", "Sorcery")]
    gs.zones.library = [_creature(f"L{i}", i) for i in range(5)]
    gs.zones.hand = []
    _SPELL_HANDLERS["Flow State"](gs, _spell("Flow State", "Sorcery"))
    assert len(gs.zones.hand) == 2 and len(gs.zones.library) == 3


def test_gratuitous_violence_buffs_our_creatures():
    from engine.card_handlers_verified import _ETB_HANDLERS
    from engine.game_state import GameState
    gs = GameState([], on_play=True)
    a, b = _creature("A", 2), _creature("B", 3)
    gs.zones.battlefield = [a, b]
    _ETB_HANDLERS["Gratuitous Violence"](gs, _spell("Gratuitous Violence", "Enchantment"))
    assert a.counters == 2 and b.counters == 2


# --- keyword attributes must come from KWTag -----------------------------------
# ~30 handlers used Tag.FLYING / DEATHTOUCH / HASTE / ..., which exist only on
# engine.keywords.KWTag -> AttributeError, swallowed outside strict mode, so the
# keyword grant (and anything after it) never happened. The engine reads keywords
# as KWTag members in card.tags (e.g. match_runner: `KWTag.DEATHTOUCH in atk.tags`).
# harness IMPERFECTIONS handlers-tag-keyword-attrs.

def _missing_tag_attrs():
    from data.card import Tag
    tree = ast.parse(open(os.path.join(ROOT, MODULES[0]), encoding="utf-8").read())
    return sorted({n.attr for n in ast.walk(tree)
                   if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                   and n.value.id in ("Tag", "_Tag") and not hasattr(Tag, n.attr)})


def test_no_keyword_attrs_on_tag():
    assert _missing_tag_attrs() == []


def _etb(name, gs, card_name, type_line):
    from data.card import Card
    from engine.card_handlers_verified import _ETB_HANDLERS
    _ETB_HANDLERS[name](gs, Card(name=card_name, mana_cost="{1}", cmc=1, type_line=type_line))


def test_vraska_joins_up_grants_deathtouch():
    from engine.keywords import KWTag
    from engine.game_state import GameState
    gs = GameState([], on_play=True)
    a, b = _creature("A", 2), _creature("B", 3)
    gs.zones.battlefield = [a, b]
    _etb("Vraska Joins Up", gs, "Vraska Joins Up", "Legendary Enchantment")
    assert KWTag.DEATHTOUCH in a.tags and KWTag.DEATHTOUCH in b.tags


def test_barbed_bloodletter_equips_best_creature():
    from engine.keywords import KWTag
    from engine.game_state import GameState
    gs = GameState([], on_play=True)
    small, big = _creature("Small", 1), _creature("Big", 4)
    gs.zones.battlefield = [small, big]
    _etb("Barbed Bloodletter", gs, "Barbed Bloodletter", "Artifact - Equipment")
    assert {KWTag.DEATHTOUCH, KWTag.LIFELINK} <= big.tags
    assert KWTag.DEATHTOUCH not in small.tags


def test_tannuk_gives_every_other_creature_haste_and_a_counter():
    # Before: buffed the FIRST creature, then crashed -- partial effect.
    from engine.keywords import KWTag
    from engine.game_state import GameState
    gs = GameState([], on_play=True)
    a, b = _creature("A", 2), _creature("B", 3)
    gs.zones.battlefield = [a, b]
    _etb("Tannuk, Steadfast Second", gs, "Tannuk, Steadfast Second", "Legendary Creature - Kavu")
    assert all(KWTag.HASTE in c.tags and c.counters == 1 for c in (a, b))


# --- any unbound global (not just Tag) -----------------------------------------
# symtable = the compiler's own scope analysis: every name a function resolves
# at module scope must be bound there (or be a builtin). Caught safe_power /
# safe_toughness unbound in Prismari Charm / Traumatic Critique / Impractical
# Joke (harness IMPERFECTIONS handlers-unbound-safe-power).

def unbound_globals(path):
    import builtins
    import symtable
    src = open(path, encoding="utf-8").read()
    top = symtable.symtable(src, path, "exec")
    bound = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported()}
    bad = []

    def walk(t):
        for ch in t.get_children():
            if ch.get_type() == "function":
                for s in ch.get_symbols():
                    n = s.get_name()
                    if s.is_global() and s.is_referenced() and n not in bound and not hasattr(builtins, n):
                        bad.append(f"{ch.get_name()} (line {ch.get_lineno()}) uses {n}")
            walk(ch)
    walk(top)
    return bad


def test_no_unbound_globals_in_handlers():
    bad = []
    for rel in MODULES:
        bad += [f"{rel}: {b}" for b in unbound_globals(os.path.join(ROOT, rel))]
    assert not bad, f"{len(bad)} unbound global reference(s):\n" + "\n".join(bad)


def test_prismari_charm_bounces_big_threat_in_match_play():
    # hand > 3 and the opponent has a power>=4 creature -> mode 3: bounce it.
    # Raised NameError (safe_power) before the fix.
    from engine.card_handlers_verified import _SPELL_HANDLERS
    from engine.game_state import GameState
    gs, opp = GameState([], on_play=True), GameState([], on_play=False)
    gs._match_opp = opp
    gs.zones.hand = [_spell(f"h{i}", "Instant") for i in range(4)]
    big = _creature("Big", 5)
    opp.zones.battlefield, opp.zones.hand = [big], []
    _SPELL_HANDLERS["Prismari Charm"](gs, _spell("Prismari Charm", "Instant"))
    assert big in opp.zones.hand and big not in opp.zones.battlefield
