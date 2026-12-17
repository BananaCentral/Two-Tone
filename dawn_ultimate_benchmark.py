"""Inspect Dawn's Ultimate usage and compare two targeting policies."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from statistics import mean, stdev
from math import sqrt

from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from utility_benchmark import equipped_team


def _group(job):
    team, label, profile, seeds, policy = job
    counts = Counter()
    wins = {}
    for seed in seeds:
        units = equipped_team(team, seed)
        row = run_weighted_battle(units, PHASE1_LINEUPS[label], profile, seed=seed,
                                  include_events=True, dawn_target_policy=policy)
        if row["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete battle")
        wins[seed] = int(row["outcome"] == "ally_victory")
        events = [e for e in row["events"] if e["actor_id"] == "dawn"
                  and e["mechanic_id"] == "dawn.investment_ultimate"]
        uses = [e for e in events if e["event_type"] == "action.resolved"]
        counts["battles"] += 1
        counts["battles_with_ultimate"] += bool(uses)
        counts["uses"] += len(uses)
        counts["self_targets"] += sum(e["target_id"] == "dawn" for e in uses)
        counts["other_targets"] += sum(e["target_id"] != "dawn" for e in uses)
        for event in events:
            amount = event["amount"]
            if event["event_type"] == "resource.changed" and amount.get("resource") == "skill_points":
                counts["sp_requested"] += amount["requested_delta"]
                counts["sp_restored"] += amount["applied_delta"]
    return counts, wins


def run_benchmark(seeds=DEFAULT_SEEDS, workers=1):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    teams = [t for t in combinations(sorted(CHARACTER_FACTORIES), 4) if "dawn" in t]
    results = {}
    for policy in ("highest_attack", "lowest_energy"):
        jobs = [(t, label, profile, seeds, policy) for t in teams
                for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
        totals = Counter()
        by_seed = Counter()
        if workers == 1:
            rows = list(map(_group, jobs))
        else:
            with ProcessPoolExecutor(workers) as pool:
                rows = list(pool.map(_group, jobs))
        for counts, wins in rows:
            totals.update(counts)
            by_seed.update(wins)
        results[policy] = (totals, by_seed)
    base = results["highest_attack"][1]
    other = results["lowest_energy"][1]
    opportunities = len(teams) * len(PHASE1_LINEUPS) * len(TEST_PROFILES)
    deltas = [100 * (other[s] - base[s]) / opportunities for s in seeds]
    center = mean(deltas)
    margin = 1.96 * stdev(deltas) / sqrt(len(deltas)) if len(deltas) > 1 else None
    return {"seeds": seeds, "policies": {k: dict(v[0]) for k, v in results.items()},
            "lowest_energy_minus_highest_attack_win_rate_pp": round(center, 2),
            "paired_seed_approx_95_interval_pp": (
                [round(center - margin, 2), round(center + margin, 2)]
                if margin is not None else None)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(run_benchmark(range(args.start_seed, args.start_seed + args.seed_count),
                                   args.workers), indent=2))
