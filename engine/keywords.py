"""
keywords.py — Oracle text keyword parser

Parses MTG oracle text to auto-tag cards with keyword abilities.
Ported and expanded from heyhaigh/mtg-ai-match (MIT) oracle parser,
adapted for Python and extended for competitive format relevance.

Usage:
    from engine.keywords import tag_keywords
    tag_keywords(card)   # mutates card.tags in place
"""

import re
from data.card import Card, Tag


# ---------------------------------------------------------------------------
# Keyword tag constants (extend Tag class)
# ---------------------------------------------------------------------------

# Add these to Tag in card.py or use directly as strings here
class KWTag:
    # Evasion
    FLYING          = "flying"
    REACH           = "reach"
    MENACE          = "menace"
    TRAMPLE         = "trample"
    SHADOW          = "shadow"
    HORSEMANSHIP    = "horsemanship"
    FEAR            = "fear"
    INTIMIDATE      = "intimidate"
    UNBLOCKABLE     = "unblockable"

    # Combat modifiers
    FIRST_STRIKE    = "first_strike"
    DOUBLE_STRIKE   = "double_strike"
    DEATHTOUCH      = "deathtouch"
    LIFELINK        = "lifelink"
    VIGILANCE       = "vigilance"
    HASTE           = "haste"
    DEFENDER        = "defender"
    INDESTRUCTIBLE  = "indestructible"
    PROWESS         = "prowess"

    # Protection / Hexproof
    HEXPROOF        = "hexproof"
    WARD            = "ward"
    PROTECTION      = "protection"
    SHROUD          = "shroud"

    # Spell timing
    FLASH           = "flash"

    # Graveyard / recursion
    UNDYING         = "undying"
    PERSIST         = "persist"
    DREDGE          = "dredge"

    # Triggered effects (from oracle text patterns)
    ETB_DRAW        = "etb_draw"       # draws on ETB
    ETB_REMOVAL     = "etb_removal"    # destroys/exiles on ETB
    ETB_BOUNCE      = "etb_bounce"     # bounces on ETB
    ETB_TOKEN       = "etb_token"      # creates token on ETB
    ETB_LIFE        = "etb_life"       # gains life on ETB
    ATTACK_TRIGGER  = "attack_trigger" # has "when ~ attacks" effect

    # Role tags (for APL decision making)
    HATE_BEAR       = "hate_bear"      # taxes / restricts opponent
    DISRUPTOR       = "disruptor"      # hand disruption
    PUMP_LORD       = "pump_lord"      # buffs other creatures
    MANA_DORK       = "mana_dork"      # produces mana


# ---------------------------------------------------------------------------
# Keyword detection rules
# Each rule: (tag_string, [regex_patterns])
# Patterns are matched against oracle_text.lower()
# ---------------------------------------------------------------------------

_KEYWORD_RULES: list[tuple[str, list[str]]] = [
    # Evasion
    (KWTag.FLYING,        [r"\bflying\b"]),
    (KWTag.REACH,         [r"\breach\b"]),
    (KWTag.MENACE,        [r"\bmenace\b"]),
    (KWTag.TRAMPLE,       [r"\btrample\b"]),
    (KWTag.SHADOW,        [r"\bshadow\b"]),
    (KWTag.FEAR,          [r"\bfear\b"]),
    (KWTag.INTIMIDATE,    [r"\bintimidate\b"]),
    (KWTag.UNBLOCKABLE,   [r"can't be blocked"]),

    # Combat
    (KWTag.FIRST_STRIKE,  [r"\bfirst strike\b"]),
    (KWTag.DOUBLE_STRIKE, [r"\bdouble strike\b"]),
    (KWTag.DEATHTOUCH,    [r"\bdeathtouch\b"]),
    (KWTag.LIFELINK,      [r"\blifelink\b"]),
    (KWTag.VIGILANCE,     [r"\bvigilance\b"]),
    (KWTag.HASTE,         [r"\bhaste\b"]),
    (KWTag.DEFENDER,      [r"\bdefender\b"]),
    (KWTag.INDESTRUCTIBLE,[r"\bindestructible\b"]),

    # Protection
    (KWTag.HEXPROOF,      [r"\bhexproof\b"]),
    (KWTag.WARD,          [r"\bward\b"]),
    (KWTag.PROTECTION,    [r"\bprotection from\b"]),
    (KWTag.SHROUD,        [r"\bshroud\b"]),

    # Timing
    (KWTag.FLASH,         [r"\bflash\b"]),

    # Prowess
    (KWTag.PROWESS,       [r"\bprowess\b"]),

    # Graveyard
    (KWTag.UNDYING,       [r"\bundying\b"]),
    (KWTag.PERSIST,       [r"\bpersist\b"]),
    (KWTag.DREDGE,        [r"\bdredge\b"]),

    # ETB triggers
    (KWTag.ETB_DRAW,      [
        r"when .{0,40} enters.{0,20}draw",
        r"enters the battlefield.{0,60}draw a card",
    ]),
    (KWTag.ETB_REMOVAL,   [
        r"when .{0,40} enters.{0,20}destroy",
        r"when .{0,40} enters.{0,20}exile",
        r"enters the battlefield.{0,60}destroy target",
        r"enters the battlefield.{0,60}exile target",
    ]),
    (KWTag.ETB_BOUNCE,    [
        r"when .{0,40} enters.{0,20}return target",
        r"enters the battlefield.{0,60}return target",
    ]),
    (KWTag.ETB_TOKEN,     [
        r"when .{0,40} enters.{0,20}create",
        r"enters the battlefield.{0,60}create a",
    ]),
    (KWTag.ETB_LIFE,      [
        r"when .{0,40} enters.{0,20}you gain",
        r"enters the battlefield.{0,60}you gain \d+ life",
    ]),
    (KWTag.ATTACK_TRIGGER,[
        r"when(ever)? .{0,40} attacks",
    ]),

    # Role tags
    (KWTag.HATE_BEAR,     [
        r"spells cost \{1\} more",
        r"noncreature spells cost",
        r"can't cast spells",
        r"players can't .{0,30} unless",
        r"opponents can't",
        r"your opponents can't",
    ]),
    (KWTag.DISRUPTOR,     [
        r"target player discards",
        r"each player discards",
        r"look at .{0,20} hand",
        r"choose a card in .{0,20} hand",
    ]),
    (KWTag.PUMP_LORD,     [
        r"other .{0,40} creatures you control get \+",
        r"creatures you control get \+",
        r"other .{0,30} get \+\d+/\+\d+",
    ]),
    (KWTag.MANA_DORK,     [
        r"\{t\}: add \{",
        r"tap: add ",
        r"adds? one mana",
    ]),
]

# Compile all patterns once at import time
_COMPILED_RULES: list[tuple[str, list[re.Pattern]]] = [
    (tag, [re.compile(p, re.IGNORECASE) for p in patterns])
    for tag, patterns in _KEYWORD_RULES
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

# Keyword abilities: a card HAS one only if it is printed as an ability of the
# card, not merely mentioned (#17). "It gains trample until end of turn",
# "target creature you control gains lifelink" and "destroy target creature
# with flying" used to tag the card itself.
KEYWORD_ABILITY_TAGS = {
    KWTag.FLYING, KWTag.REACH, KWTag.MENACE, KWTag.TRAMPLE, KWTag.SHADOW,
    KWTag.FEAR, KWTag.INTIMIDATE, KWTag.FIRST_STRIKE, KWTag.DOUBLE_STRIKE,
    KWTag.DEATHTOUCH, KWTag.LIFELINK, KWTag.VIGILANCE, KWTag.HASTE,
    KWTag.DEFENDER, KWTag.INDESTRUCTIBLE, KWTag.HEXPROOF, KWTag.WARD,
    KWTag.PROTECTION, KWTag.SHROUD, KWTag.FLASH, KWTag.PROWESS,
    KWTag.UNDYING, KWTag.PERSIST, KWTag.DREDGE,
}
# "This creature has flying as long as <condition>", "... during your turn",
# "has flying and trample if it devoured", "Max speed -- this creature has
# double strike", "whenever ..., if ~ has defender, it ... gains trample",
# "~ has hexproof unless it's attacking", "{3}: until end of turn, ~ gains
# trample": the tagger cannot evaluate a condition, a trigger or an activation,
# so a clause (a sentence part between semicolons) holding one is never a
# self-grant (#140). "until end of turn" / "this turn" grants come from the
# resolving effect, not deck load. Where the engine evaluates a condition,
# GameState._check_continuous sets and unsets the keyword (Dragon's Rage
# Channeler, Bloodghast, ...).
_CONDITIONAL = re.compile(
    r"as long as|during (?:your|each of your) turns?|max speed|\bif\b|\bwhen(?:ever)?\b"
    r"|\bunless\b|until end of turn|this turn|:")

# Conditional keywords the engine cannot evaluate, kept always on as a
# documented approximation. Tagged at deck load so every play path (APL and
# the heuristic _simple_play_turn) sees them. Scryfall does not list these.
APPROXIMATED_CONDITIONAL = {
    # hexproof only on your turn; the card is modeled as always a creature,
    # and removal only lands on it when it is one (your turn)
    "Kaito, Bane of Nightmares": KWTag.HEXPROOF,
    # ponytail: hexproof unless its controller cast a spell this turn. Wrong on
    # any turn its controller cast one, including the turn it was flashed in.
    # Both match engines reset spell counts only for the active player, so the
    # count is stale on the opponent's turn; fix that before evaluating it.
    "Stoic Sphinx": KWTag.HEXPROOF,
    # ponytail: first strike only during your turn. Right when attacking, wrong
    # when blocking; combat knows the attacking side, model it there later.
    "Razorkin Needlehead": KWTag.FIRST_STRIKE,
}

# Static "this creature has protection from <chosen quality>" that Scryfall's
# keywords list omits (full local Oracle scan, #140). The Scryfall check keeps
# the parser's tag for these. Mirror Golem (no protection until it imprints)
# and Knight in _____ Armor (sticker) are left out on purpose.
SCRYFALL_OMITS = {name: KWTag.PROTECTION for name in (
    "True-Name Nemesis", "Order of the Stars", "Voice of All",
    "Empty-Shrine Kannushi", "Lavabrink Venturer")}

_KEYWORD_WORDS = (
    "flying|reach|menace|trample|shadow|fear|intimidate|first strike|double strike|"
    "deathtouch|lifelink|vigilance|haste|defender|indestructible|hexproof|ward|"
    "protection from|shroud|flash|prowess|undying|persist|dredge"
)
# One item of a keyword line: a keyword, optionally with a cost, number or
# quality ("ward {2}", "dredge 3", "protection from red", "hexproof from black").
# Anything else after the keyword ("flying creatures you control get +1/+1")
# is a sentence about other things, not a keyword line.
_KEYWORD_ITEM = re.compile(
    rf"^(?:{_KEYWORD_WORDS})"
    r"(?: ?(?:\{[^}]+\})+| x| \d+| ?\u2014[^.]*|(?<=from) [^.]*| from [^.]*)?\.?$")
# "This creature has flying", "<Card name> has flying and lifelink as long as ..."
# Also "this creature gets +2/+2, has flying, and ...".
# The subject starts the clause (after an optional ability-word dash):
# "creatures blocking or blocked by this creature have lifelink" is not one.
_SELF_GRANT = re.compile(
    r"(?:^|\u2014 ?)(?:this creature|this permanent|~)(?: also)?"
    r"(?: gets? [+-]\d+/[+-]\d+(?:,| and))? (?:has|have) ([^.\n]*)")
_REMINDER = re.compile(r"\([^)]*\)")


def keyword_text(card: Card) -> str:
    """The part of a card's oracle text that states its OWN keyword abilities.

    Kept: keyword lines (a line that, with reminder text removed, is a
    comma-separated list of keyword abilities) and what follows "this creature
    has" / "<card name> has". Dropped: everything a card grants to something
    else, grants "until end of turn" or only under a condition, or only refers to.
    """
    text = _REMINDER.sub("", (card.oracle_text or "").lower())
    name = (card.name or "").lower()
    if name:
        text = text.replace(name, "~").replace(name.split(",")[0], "~")
    kept = []
    for line in text.split("\n"):
        line = line.strip()
        items = [i.strip() for i in re.split(r"[,;]", line) if i.strip()]
        if items and all(_KEYWORD_ITEM.match(i) for i in items):
            kept.append(line)
    for clause in re.split(r"(?<=\.)\s+|\n|;", text):
        if _CONDITIONAL.search(clause):
            continue
        kept += [m.group(1) for m in _SELF_GRANT.finditer(clause.strip())]
    return "\n".join(kept)


def _matching_tags(card: Card) -> set[str]:
    full = (card.oracle_text or "").lower()
    own = keyword_text(card)
    return {tag for tag, patterns in _COMPILED_RULES
            if any(p.search(own if tag in KEYWORD_ABILITY_TAGS else full) for p in patterns)}


def _scryfall_lists(tag: str, listed: set[str]) -> bool:
    # KWTag "first_strike" vs Scryfall "First strike"; "Hexproof from" counts as hexproof
    name = tag.replace("_", " ")
    return any(k == name or k.startswith(name + " ") for k in listed)


def tag_keywords(card: Card, scryfall_keywords=None, oracle_name=None) -> set[str]:
    """
    Parse card.oracle_text and add matching keyword tags to card.tags.
    Returns the set of newly added tags.

    scryfall_keywords: the card's Scryfall `keywords` list, when known (deck
    load). A keyword ability tag the text parser finds but Scryfall does not
    list is dropped (#140), except SCRYFALL_OMITS. None = no metadata: the
    text parser alone. APPROXIMATED_CONDITIONAL is added either way.
    oracle_name: the resolved Oracle name (deck load); card.name keeps the
    decklist spelling ("true-name nemesis"), so the exception maps use this.
    """
    if not card.oracle_text:
        return set()
    name = oracle_name or card.name
    tags = _matching_tags(card)
    if scryfall_keywords is not None:
        listed = {k.lower() for k in scryfall_keywords}
        tags = {t for t in tags if t not in KEYWORD_ABILITY_TAGS or _scryfall_lists(t, listed)
                or SCRYFALL_OMITS.get(name) == t}
        # has_keyword trusts the tags over the text fallback for this text
        card.keywords_checked_text = card.oracle_text
    if name in APPROXIMATED_CONDITIONAL:
        tags.add(APPROXIMATED_CONDITIONAL[name])
    added = tags - set(card.tags)
    card.tags.update(added)
    return added


def get_keywords(card: Card) -> set[str]:
    """Return keyword tags without modifying the card (read-only)."""
    if not card.oracle_text:
        return set()
    return _matching_tags(card)


# ---------------------------------------------------------------------------
# Phase 3.5 Stage C: Protection cluster targeting helpers (2026-04-27)
# ---------------------------------------------------------------------------

def can_be_targeted_by(target: Card, source: Card = None,
                       controller_is_opp: bool = True) -> bool:
    """True if `target` can legally be targeted.

    Stage C v1: filters SHROUD (always) + HEXPROOF (when source is opp-
    controlled) + PROTECTION (when source provided and matches X).

    Args:
      target: the Card being targeted
      source: the Card casting the spell/ability (None = skip protection
        check; HEXPROOF/SHROUD checks still apply)
      controller_is_opp: True when our spell targets their creature.
        HEXPROOF only restricts opp-targeting; shroud restricts both.

    Returns False if targeting illegal, True otherwise.
    """
    if KWTag.SHROUD in target.tags:
        return False
    if controller_is_opp and KWTag.HEXPROOF in target.tags:
        return False
    if source is not None and KWTag.PROTECTION in target.tags:
        if _protection_blocks(target, source):
            return False
    return True


def ward_cost(target: Card, controller_is_opp: bool = True) -> int:
    """Return ward mana cost N if target has WARD and source is opp-
    controlled. Returns 0 if no ward applies.

    v1 limitation: parses 'Ward N' / 'Ward {N}' from oracle text only.
    Non-mana ward variants (Pay X life, discard, sacrifice) treated as
    cost 1 fallback. Logged in IMPERFECTIONS for follow-up.
    """
    if not controller_is_opp:
        return 0
    if KWTag.WARD not in target.tags:
        return 0
    return _parse_ward_cost(target)


def _parse_ward_cost(card: Card) -> int:
    """Extract N from 'Ward N' / 'Ward {N}' oracle text. Returns 1 as
    conservative default when WARD tag present but cost unparseable."""
    if not card.oracle_text:
        return 1
    m = re.search(r'ward\s+\{?(\d+)\}?', card.oracle_text.lower())
    return int(m.group(1)) if m else 1


def _protection_blocks(target: Card, source) -> bool:
    """True if target has 'Protection from X' clause and source matches X.

    v1 covers: protection from <color>, from creatures, from multicolored,
    from everything. Other variants (specific names, instants, spells)
    return False (conservative) and can be added per-card as needed.
    """
    if not target.oracle_text:
        return False
    matches = re.findall(r'protection from (\w+)', target.oracle_text.lower())
    if not matches:
        return False
    source_colors = set(getattr(source, 'colors', None) or [])
    source_types = (getattr(source, 'type_line', None) or "").lower()
    color_map = {'white': 'W', 'blue': 'U', 'black': 'B',
                 'red': 'R', 'green': 'G'}
    for prot in matches:
        if prot in color_map and color_map[prot] in source_colors:
            return True
        if prot == 'creatures' and 'creature' in source_types:
            return True
        if prot == 'multicolored' and len(source_colors) > 1:
            return True
        if prot == 'everything':
            return True
    return False


# ---------------------------------------------------------------------------


def describe_keywords(card: Card) -> str:
    """Return a human-readable list of keyword abilities detected."""
    kw = {t for t in card.tags if t in {
        KWTag.FLYING, KWTag.REACH, KWTag.MENACE, KWTag.TRAMPLE,
        KWTag.FIRST_STRIKE, KWTag.DOUBLE_STRIKE, KWTag.DEATHTOUCH,
        KWTag.LIFELINK, KWTag.VIGILANCE, KWTag.HASTE, KWTag.HEXPROOF,
        KWTag.INDESTRUCTIBLE, KWTag.FLASH, KWTag.WARD, KWTag.DEFENDER,
        KWTag.HATE_BEAR, KWTag.PUMP_LORD, KWTag.MANA_DORK,
    }}
    return ", ".join(sorted(kw)) if kw else "none"


# ---------------------------------------------------------------------------
# Quick test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    from data.card import Card, Tag

    test_cards = [
        Card(
            name="Mantis Rider",
            mana_cost="{R}{W}{U}",
            cmc=3,
            type_line="Creature — Human Monk",
            oracle_text="Flying, vigilance, haste",
            power="3", toughness="3",
            colors=["R", "W", "U"],
        ),
        Card(
            name="Thalia, Guardian of Thraben",
            mana_cost="{1}{W}",
            cmc=2,
            type_line="Legendary Creature — Human Soldier",
            oracle_text="First strike\nNoncreature spells cost {1} more to cast.",
            power="2", toughness="1",
            colors=["W"],
        ),
        Card(
            name="Reflector Mage",
            mana_cost="{1}{W}{U}",
            cmc=3,
            type_line="Creature — Human Wizard",
            oracle_text="When Reflector Mage enters the battlefield, return target creature an opponent controls to its owner's hand. That creature's owner can't cast spells with that name until your next turn.",
            power="2", toughness="3",
            colors=["W", "U"],
        ),
        Card(
            name="Noble Hierarch",
            mana_cost="{G}",
            cmc=1,
            type_line="Creature — Human Druid",
            oracle_text="Exalted (Whenever a creature you control attacks alone, that creature gets +1/+1 until end of turn.)\n{T}: Add {G}, {W}, or {U}.",
            power="0", toughness="1",
            colors=["G"],
        ),
    ]

    for card in test_cards:
        new_tags = tag_keywords(card)
        print(f"\n{card.name}")
        print(f"  Keywords detected: {describe_keywords(card)}")
        print(f"  All tags: {sorted(card.tags)}")
