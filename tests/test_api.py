"""tests/test_api.py — Integration tests for the MTG Sim API.
Run: python tests/test_api.py
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_list_decks():
    from api.sim_api import MTGSim
    sim = MTGSim(workers=1)
    decks = sim.list_decks()
    # The list grows as decks are added; it had rotted at a hardcoded 15 (#133).
    assert len(decks) >= 15, f"Expected at least 15 decks, got {len(decks)}"
    assert "Boros Energy" in decks

def test_matchup():
    from api.sim_api import MTGSim
    sim = MTGSim(workers=4)
    r = sim.matchup("Boros Energy", "Izzet Prowess", n=100)
    assert 25 <= r['a_wr'] <= 75, f"Expected 25-75%, got {r['a_wr']}"
    assert r['n_games'] == 100

def test_bo3():
    from api.sim_api import MTGSim
    sim = MTGSim(workers=4)
    b = sim.bo3("Boros Energy", "Izzet Prowess", n=50)
    assert 20 <= b['match_wr'] <= 80
    assert b['n_matches'] == 50

def test_swap():
    from api.sim_api import MTGSim
    sim = MTGSim(workers=4)
    s = sim.test_swap("Boros Energy", "Phlage, Titan of Fire's Fury",
                      "Lightning Bolt", opponent="Izzet Prowess", n=100)
    assert 'delta' in s
    assert -30 <= s['delta'] <= 30

def test_meta_solve():
    from api.sim_api import MTGSim
    sim = MTGSim(workers=4)
    meta = sim.meta_solve(n_per=50)
    # One ranking per deck; which deck is first is a result, not a contract.
    assert len(meta['rankings']) == len(sim.list_decks())
    assert "Boros Energy" in [r['deck'] for r in meta['rankings']]
    assert meta['total_games'] > 0

def test_bo3_matrix_worker():
    # #130: the worker had been split in two, returned None and read
    # undefined names, so the Bo3 matrix crashed on its first pair.
    from api.sim_api import MTGSim, _bo3_worker
    sim = MTGSim(workers=1)
    sim._ensure_loaded()
    a, b = "Boros Energy", "Izzet Prowess"
    out = _bo3_worker((sim._decks[a], sim._decks[b], sim._sbs[a], sim._sbs[b],
                       a, b, 6, 1, sim.get_apl(a), sim.get_apl(b), None, None))
    assert out[:2] == (a, b) and out[2] + out[3] == 6, out

if __name__ == '__main__':
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print(f"  PASS {name}")
                passed += 1
            except Exception as e:
                print(f"  FAIL {name}: {e}")
                failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)   # a failed check must fail the process (#9)
