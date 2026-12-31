"""The field-weighted win rate leaves out combo cells that are Legacy Humans'
number standing in for our deck (#25), renormalizes over the rest, and
reports the excluded share.

Run: python tests/test_field_weighted_excludes_mismodeled.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parallel_sim import cell_flag, field_weighted

good = {"opp": "A", "field_pct": 30.0, "match": 60.0}
good2 = {"opp": "B", "field_pct": 10.0, "match": 40.0}
bad = {"opp": "Neobrand", "field_pct": 20.0, "match": 99.0, "our_side_modeled": False}
err = {"opp": "C", "field_pct": 5.0, "match": 0, "error": "boom"}

# the stand-in cell does not move the headline; its share is reported
assert field_weighted([good, good2, bad, err]) == (55.0, 20.0)
assert field_weighted([good, good2]) == (55.0, 0.0)
# nothing valid left: unavailable, not 0% and not the stand-in number
assert field_weighted([bad]) == (None, 20.0)
assert field_weighted([]) == (None, 0.0)
assert cell_flag(bad).strip() == "[!COMBO MODEL]" and cell_flag(good) == ""
print("test_field_weighted_excludes_mismodeled: OK")

# end to end on the reader: a saved run with no valid cell shows "unavailable", not 0.0%
import contextlib
import io

import dashboard

saved = {"our_deck": "X", "format": "modern", "field_weighted_match": 0,
         "field_weighted_available": False, "excluded_field_pct": 20.0, "results": [bad]}
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    dashboard.print_run(saved)
out = buf.getvalue()
assert "unavailable" in out and "0.0% field-weighted" not in out and "NEGATIVE EV" not in out, out
# older saved runs (no flag) still print their number
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    dashboard.print_run({"our_deck": "X", "format": "modern", "field_weighted_match": 55.0,
                         "results": [good]})
assert "55.0% field-weighted" in buf.getvalue()
print("reader: OK")

# Izzet Lessons and Jeskai Lute are flagged under every name the drivers use,
# and their near-namesakes are not.
from mismodeled_matchups import lookup

for name in ("Izzet Lessons", "izzetlesson", "izzetlessons", "Jeskai Lute Control", "jeskailute"):
    assert lookup(name) and lookup(name)["direction"] == "UNUSABLE", name
for name in ("Izzet Prowess", "izzetprowessstandard",
             "Jeskai Control", "jeskaicontrol", "Jeskai Blink"):
    assert lookup(name) is None, name
# Spellementals has its own flag (underpowered), not the Lessons one
assert lookup("Izzet Spellementals")["direction"] != "UNUSABLE"
print("lessons flagged: OK")

# #139: a deck run by another archetype's APL is flagged on its exact name only.
for name in ("Boros Dragons", "Four-Color Elemental", "orzhovblink"):
    assert lookup(name) and lookup(name)["direction"] == "BORROWED APL", name
# "Dimir Midrange" got its own pilot (apl/dimir_midrange_modern_match.py) and lost the flag.
for name in ("Dimir Midrange", "dimirmidrangejermey", "dimirmidrangestd", "Azorius Blink", "blink", "golgari", "Golgari Midrange",
             "Azorius Omniscience"):
    assert lookup(name) is None, name
# Selesnya Landfall runs its own APL: flagged as a Landfall deck, not as borrowed
assert lookup("Selesnya Landfall")["direction"] != "BORROWED APL"
# every flagged key is in the drift baseline, so a fixed APL drops out of both
import json
_base = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "apl_deck_drift_baseline.json")))
from mismodeled_matchups import BORROWED_APL
_absent = sorted(k for k in BORROWED_APL if k not in _base)
assert not _absent, f"flagged as borrowed but no longer drifting -- remove the flag: {_absent}"
print("borrowed flagged: OK")
