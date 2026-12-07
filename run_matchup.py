"""
run_matchup.py — Single matchup runner (called by parallel_launcher)

Usage:
    python run_matchup.py OUR_DECK OPP_DECK FIELD_PCT N SEED FORMAT TYPE
    python run_matchup.py "Boros Energy" "Amulet Titan" 8.7 1000 42 modern combo
    python run_matchup.py "Legacy Humans" "Eldrazi Stompy" 6.4 1000 43 legacy fair
"""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from matchup_jobs import matchup_job_path, ensure_parent
os.makedirs("data/matchup_jobs", exist_ok=True)


def bo3_win(g1: float, g2: float, g3: float = None,
            play_advantage: float = 3.0) -> float:
    """
    Bo3 match win% with correct play/draw state tracking.

    MTG rules modeled:
      G1  : 2d6 roll, highest wins, ties reroll -> exactly 50/50 play/draw
      Win game N  -> opponent LOST -> opponent CHOOSES next game -> picks play
                    -> YOU are on DRAW for game N+1
      Lose game N -> YOU LOST    -> YOU CHOOSE next game         -> you pick play
                    -> YOU are on PLAY for game N+1
      Each match: fresh 60-card main + 15-card SB, no carry-over between rounds.

    Parameters (all as percentages, 0-100):
      g1             : our avg G1 win rate (50/50 play/draw embedded)
      g2             : our avg G2 win rate WITH SB (50/50 play/draw embedded)
      g3             : our avg G3 win rate WITH SB (default = g2)
      play_advantage : play vs draw edge % (default 3%). Derives:
                         on_play  = avg + PADV/2
                         on_draw  = avg - PADV/2
    """
    PADV = play_advantage / 2

    def split(avg):
        return (min(99.0, avg + PADV) / 100,
                max( 1.0, avg - PADV) / 100)

    g1p, g1d = split(g1)
    g2p, g2d = split(g2)
    g3_val   = g3 if g3 is not None else g2
    g3p, g3d = split(g3_val)

    match = 0.0
    for g1_wr, weight in [(g1p, 0.5), (g1d, 0.5)]:
        # WIN G1: they lost -> they choose G2 -> they pick play -> WE ON DRAW G2
        win_g2          = g1_wr * g2d
        win_g2_lose_g3  = g1_wr * (1-g2d) * g3p   # we lost G2 -> we choose G3 -> ON PLAY

        # LOSE G1: we lost -> we choose G2 -> we pick play -> WE ON PLAY G2
        lose_win_g2        = (1-g1_wr) * g2p
        lose_win_g2_win_g3 = lose_win_g2 * g3d    # they lost G2 -> they choose G3 -> WE ON DRAW

        match += weight * (win_g2 + win_g2_lose_g3 + lose_win_g2_win_g3)

    return round(match * 100, 1)


def _get_sb_premium(our_deck, opp_name, format_name):
    """Load our APL and ask for matchup-specific SB premium."""
    try:
        from generate_matchup_data import load_deck_and_apl
        _, _, apl = load_deck_and_apl(our_deck, format_name)
        if apl and hasattr(apl, 'sideboard_premium'):
            return apl.sideboard_premium(opp_name, format_name)
    except Exception:
        pass
    return 6.0


def _run_combo(result, opp_name, format_name, n, seed):
    """
    Combo matchup:
      G1: real DB data if available (preferred), else ComboKillSampler
      G2/G3: G1 + our deck's sideboard_premium
    """
    from engine.combo_model import run_combo_matchup

    our_deck = result.get("our_deck", "Legacy Humans")

    # Try real DB data for G1 first — always preferred over kill-turn sampler
    g1 = None
    try:
        from meta_bridge import get_real_matchup
        g1 = get_real_matchup(our_deck, opp_name, format_name, min_matches=20)
        if g1 is not None:
            result["g1_source"] = "db"
    except Exception:
        pass

    # Fall back to combo kill-turn sampler
    if g1 is None:
        g1_data = run_combo_matchup(opp_name, n=n, game=1, seed=seed,
                                    format_name=format_name, our_deck=our_deck)
        g1 = g1_data["win_pct"]
        result["avg_turns"] = g1_data.get("avg_turns", 0)
        result["hard_stop"] = g1_data.get("hard_stop_rate", 0)
        result["g1_source"] = "com"
        # False = the number is Legacy Humans' win rate standing in for ours
        result["our_side_modeled"] = g1_data.get("our_side_modeled", True)

    sb  = _get_sb_premium(our_deck, opp_name, format_name)
    g2  = min(98.0, g1 + sb)
    g3  = min(98.0, g1 + sb * 0.75)
    result.update({"g1": g1, "g2": round(g2,1), "g3": round(g3,1),
                   "match": bo3_win(g1, g2, g3)})


# Archetypes whose stub decks lack real interaction — credibility cap applied to SIM G1
INTERACTIVE = {
    "thoughtseize","midrange","control","murktide","frog",
    "rakdos","jund","esper","dimir","grixis",
    "delver","tempo","taxes","death and","prison",
    "four-color","four color","bant","azorius","jeskai",
    "gruul","stompy",
}

# Our aggro decks shouldn't be floored lower than 25% vs anything
AGGRO_OUR = {"aggro","prowess","burn","swiftspear","mono red","gruul","humans"}


def _pick_sb_plan(pilot, opp_pilot, guide):
    """The plan `pilot` boards with against `opp_pilot` (#128): its own
    MATCHUP_SB_PLANS / SB_PLANS entry first, then the external guide plan,
    else () -- which run_bo3 reads as "do not sideboard". `guide` is a
    zero-arg callable returning (sb_in, sb_out); it is only called when the
    pilot has no plan, so a known pilot never touches the guide folder."""
    from engine.bo3_match import _plan_from_pilot
    own = _plan_from_pilot(pilot, opp_pilot)
    if own and (own[0] or own[1]):
        return own
    book = guide()
    return book if (book[0] or book[1]) else ()


def _lazy_guide(deck, opp):
    """get_sb_plan(deck, opp), called at most once and only on demand."""
    memo = []
    def guide():
        if not memo:
            from engine.sideboard import get_sb_plan
            memo.append(get_sb_plan(deck, opp))
        return memo[0]
    return guide


def _run_fair(result, our_deck, opp_name, format_name, n, seed, inner_workers=1):
    """
    Fair matchup simulation with REAL sideboarding.
    
    Strategy:
      1. Our deck has a canonical match APL, or an external guide plan: real
         Bo3. Each side boards with its pilot's own plan, else its guide
         plan, else not at all (_pick_sb_plan).
      2. Otherwise: fall back to G1 sim + sb_premium heuristic
    """
    from generate_matchup_data import load_deck_and_apl

    # ── Load decks ──
    our_main, our_side, our_apl = load_deck_and_apl(our_deck, format_name)
    opp_main, opp_side, opp_apl = load_deck_and_apl(opp_name, format_name)

    if not our_main or not opp_main:
        raise ValueError(f"Could not load deck for {opp_name}")

    # Guide plans are read only when a pilot has no plan of its own (#128).
    our_guide = _lazy_guide(our_deck, opp_name)
    opp_guide = _lazy_guide(opp_name, our_deck)

    # Route to the real match-APL Bo3 (Path A) whenever our deck has a
    # canonical MATCH_APL; MATCH_APL_REGISTRY membership is the canonical-vs-
    # shim test get_match_apl() makes (a miss yields a GoldfishAdapter). A deck
    # without one still takes Path A if its guide has a plan.
    try:
        from apl import MATCH_APL_REGISTRY, _normalize_key
        has_our_match_apl = _normalize_key(our_deck) in MATCH_APL_REGISTRY
    except Exception:
        has_our_match_apl = False

    # ── Path A: Real Bo3 with actual sideboarding ──
    if has_our_match_apl or any(our_guide()):
        our_mapl = opp_mapl = None
        try:
            from apl import get_match_apl
            our_mapl = get_match_apl(our_deck)
            opp_mapl = get_match_apl(opp_name)
        except Exception as e:
            print(f"  [Bo3 failed, falling back to heuristic: {e}]")

        if our_mapl and opp_mapl:
            # Both sides choose the same way (#128). The old code passed
            # ([], []) for our side when no guide plan existed, which run_bo3
            # reads as "do not board", so the deck under test never sideboarded
            # while its opponent did. Picked outside the try below so a strict
            # (SIM_DEBUG) guide failure reaches the job error handler instead
            # of turning into a heuristic result.
            sb_plan_a = _pick_sb_plan(our_mapl, opp_mapl, our_guide)
            sb_plan_b = _pick_sb_plan(opp_mapl, our_mapl, opp_guide)
            has_our_sb, has_opp_sb = bool(sb_plan_a), bool(sb_plan_b)
            try:
                from engine.bo3_match import run_bo3_set
                # Build sideboard dicts from loaded side cards
                our_sb_dict = {}
                for c in (our_side or []):
                    our_sb_dict[c.name] = our_sb_dict.get(c.name, 0) + 1
                opp_sb_dict = {}
                for c in (opp_side or []):
                    opp_sb_dict[c.name] = opp_sb_dict.get(c.name, 0) + 1

                bo3 = run_bo3_set(
                    our_mapl, our_main, our_sb_dict,
                    opp_mapl, opp_main, opp_sb_dict,
                    sb_plan_a=sb_plan_a,
                    sb_plan_b=sb_plan_b,
                    n=n, mix_play_draw=True, seed=seed,
                    n_workers=inner_workers,
                )

                result.update({
                    "g1":      bo3.g1_wr_a,
                    "g2":      bo3.g2_wr_a,
                    "g3":      bo3.g3_wr_a if bo3.g3_wr_a else bo3.g2_wr_a,
                    "match":   bo3.match_wr_a(),
                    "g3_rate": bo3.g3_rate,
                    "g1_source": "bo3",
                    "sb_mode": "real",
                    "our_sb":  has_our_sb,
                    "opp_sb":  has_opp_sb,
                    "sb_moves":   bo3.sb_moves,     # cards (ours, theirs) brought in
                    "sb_skipped": bo3.sb_skipped,   # plan moves that could not be made
                })

                # Apply credibility caps
                _apply_caps(result, our_deck, opp_name)
                return
            except Exception as e:
                print(f"  [Bo3 failed, falling back to heuristic: {e}]")

    # ── Path B: Fallback — G1 sim + sb_premium heuristic ──
    # Try real DB data first
    real_g1 = None
    try:
        from meta_bridge import get_real_matchup
        real_g1 = get_real_matchup(our_deck, opp_name, format_name, min_matches=20)
    except Exception:
        pass

    if real_g1 is None:
        from engine.match_runner import run_match_set

        r = run_match_set(our_apl, our_main, opp_apl, opp_main,
                          n=n, seed=seed, mix_play_draw=True,
                          n_workers=inner_workers)
        real_g1 = r.win_pct()
        result["g1_source"] = "sim"
    else:
        result["g1_source"] = "db"

    # Apply credibility caps to G1
    _apply_caps_g1(result, real_g1, our_deck, opp_name)
    real_g1 = result.get("g1", real_g1)

    sb  = _get_sb_premium(our_deck, opp_name, format_name)
    g2  = min(98.0, real_g1 + sb)
    g3  = min(98.0, real_g1 + sb * 0.75)
    result.update({"g1": real_g1, "g2": round(g2,1), "g3": round(g3,1),
                   "match": bo3_win(real_g1, g2, g3), "sb_mode": "heuristic"})


def _apply_caps(result, our_deck, opp_name):
    """Apply credibility caps to Bo3 match results."""
    match_wr = result.get("match", 50.0)
    opp_lower = opp_name.lower()
    our_lower = our_deck.lower()

    if match_wr > 75 and any(k in opp_lower for k in INTERACTIVE):
        result["match"] = min(match_wr, 70.0)
        result["match_capped"] = True

    if match_wr < 25 and any(k in our_lower for k in AGGRO_OUR):
        result["match"] = max(match_wr, 25.0)
        result["match_floored"] = True


def _apply_caps_g1(result, g1, our_deck, opp_name):
    """Apply credibility caps to G1 win rate (heuristic path)."""
    opp_lower = opp_name.lower()
    our_lower = our_deck.lower()

    if g1 > 75 and any(k in opp_lower for k in INTERACTIVE):
        g1 = min(g1, 65.0)
        result["g1_capped"] = True

    if g1 < 25 and any(k in our_lower for k in AGGRO_OUR):
        g1 = max(g1, 25.0)
        result["g1_floored"] = True

    result["g1"] = g1



def main():
    our_deck    = sys.argv[1]
    opp_name    = sys.argv[2]
    field_pct   = float(sys.argv[3])
    n           = int(sys.argv[4])
    seed        = int(sys.argv[5])
    format_name = sys.argv[6]
    mtype       = sys.argv[7]
    inner_workers = int(sys.argv[8]) if len(sys.argv) > 8 else 1

    out_path = ensure_parent(matchup_job_path(our_deck, opp_name))

    t0     = time.time()
    result = {"opp": opp_name, "our_deck": our_deck, "field_pct": field_pct,
              "type": mtype, "n": n, "error": None}
    try:
        if mtype == "combo":
            _run_combo(result, opp_name, format_name, n, seed)
        else:
            _run_fair(result, our_deck, opp_name, format_name, n, seed, inner_workers)

        result["elapsed"] = round(time.time() - t0, 1)
        print(f"OK  [{result.get('g1_source','?').upper()}] {opp_name}: "
              f"G1={result['g1']:.1f}%  Match={result['match']:.1f}%  "
              f"({result['elapsed']}s)")
        if "sb_moves" in result:
            (mo, mt), (so, st) = result["sb_moves"], result["sb_skipped"]
            flag = (("  [!SB-PARTIAL]" if so or st else "")
                    + ("  [!SB-ONE-SIDED]" if (mo > 0) != (mt > 0) else "")
                    + ("  [!SB-NONE]" if not (mo or mt) else ""))
            print(f"    SB moved {mo}/{mt} (ours/theirs), skipped {so}/{st}{flag}")

    except Exception as e:
        import traceback
        result["error"]   = str(e)
        result["elapsed"] = round(time.time() - t0, 1)
        traceback.print_exc(file=sys.stderr)
        print(f"ERR {opp_name}: {e}")

    with open(out_path, "w") as f:
        json.dump(result, f)


if __name__ == "__main__":
    main()
