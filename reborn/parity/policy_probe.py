"""Compare rating policies on the same Python combat engine.

Only the three approved weighted profiles are included. Results do not
establish Rust engine parity.
"""
import argparse
import json
from itertools import combinations
import math
import os
from pathlib import Path
import random
from statistics import mean, stdev
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["TWOTONE_DISABLE_NATIVE"] = "1"

import enemy_controller
import rating_runner as policy
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rune_synergy import recommend_team, synergy_runes
from runes import equip_runes


TEAMS = (
    ("soul", "dawn", "dylan", "luna"),
    ("logan", "lily", "tsunade", "angel"),
    ("aurora", "shade", "soul", "luna"),
)
ENCOUNTERS = ("monkeys", "tiger_unicorn_goblin_slime", "bear_unicorn_goblin_slime")


def battle_result(allies, lineup, profile, seed):
    battle = enemy_controller.Phase1Battle(allies, enemy_controller.phase1_enemies(lineup),
                                            seed=seed, compact_events=True, minimal_events=True)
    battle.action_rng = random.Random(seed + 1_000_003)
    battle.target_rng = random.Random(seed + 2_000_033)
    battle.tie_rng = random.Random(seed + 3_000_091)
    turns = policy._run_battle_loop(battle, policy.TEST_PROFILES[profile], 10000, "highest_attack")
    if battle.outcome not in ("ally_victory", "enemy_victory"):
        raise RuntimeError(f"Incomplete battle: seed={seed}, outcome={battle.outcome}")
    return battle.outcome == "ally_victory", turns


def compare(count, start=0):
    if count < 1 or start < 0:
        raise ValueError("Use a positive seed count and nonnegative starting seed")
    rows = []
    profiles = tuple(policy.TEST_PROFILES)
    if len(profiles) != 3:
        raise ValueError("Rating requires exactly three profiles")
    pairs = tuple(combinations(profiles, 2))
    differences = {pair: [0.0] * count for pair in pairs}
    strata = len(TEAMS) * len(ENCOUNTERS)
    for team in TEAMS:
        builds = recommend_team(team)
        allies = tuple(equip_runes(CHARACTER_FACTORIES[n](),
                                   synergy_runes(n, builds[n], 0, team=team)).unit for n in team)
        for encounter in ENCOUNTERS:
            lineup = PHASE1_LINEUPS[encounter]
            results = {profile: [battle_result(allies, lineup, profile, seed)
                                 for seed in range(start, start + count)]
                       for profile in profiles}
            for profile, values in results.items():
                rows.append({"team": team, "encounter": encounter, "profile": profile,
                             "seeds": count, "wins": sum(win for win, _ in values),
                             "mean_turns": round(mean(t for _, t in values), 2)})
            for left, right in pairs:
                for index, (a, b) in enumerate(zip(results[left], results[right])):
                    differences[left, right][index] += (int(a[0]) - int(b[0])) / strata
    summary = {}
    for profile in profiles:
        subset = [row for row in rows if row["profile"] == profile]
        wins = sum(row["wins"] for row in subset)
        summary[profile] = {"battles": count * strata, "wins": wins,
                            "win_rate_percent": round(100 * wins / (count * strata), 2)}
    comparisons = []
    for (left, right), values in differences.items():
        delta = 100 * mean(values)
        margin = 196 * stdev(values) / math.sqrt(count) if count > 1 else None
        comparisons.append({"left": left, "right": right,
                            "left_minus_right_pp": round(delta, 2),
                            "approx_95pct_interval_pp": ([round(delta - margin, 2), round(delta + margin, 2)]
                                                        if margin is not None else None)})
    return {"scope": "Python combat engine; three approved weighted profiles",
            "start_seed": start, "summary": summary, "comparisons": comparisons, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--start-seed", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(compare(args.seeds, args.start_seed), indent=2))
