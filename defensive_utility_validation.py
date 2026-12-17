"""Compare defensive HPI accounting with paired effect-removal simulations.

The outcome differences are diagnostic measurements, not additive HPI.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations
import json
from math import sqrt
from statistics import mean, stdev
from time import perf_counter

from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from utility_benchmark import equipped_team

EFFECTS = {
    "logan.blood_pact": "logan",
    "logan.blood_shield.protection": "logan",
    "logan.blood_thirst.taunt": "logan",
    "rune.dark_matter": "luna",
}


def _disable(units, wearer, effect):
    return [replace(unit, disabled_mechanics=(*unit.disabled_mechanics, effect))
            if unit.unit_id == wearer else unit for unit in units]


def _group(job):
    team, label, profile, seeds = job
    effects = {effect: wearer for effect, wearer in EFFECTS.items() if wearer in team}
    rows = []
    for seed in seeds:
        units = equipped_team(team, seed)
        baseline = run_weighted_battle(units, PHASE1_LINEUPS[label], profile, seed=seed)
        if baseline["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete baseline")
        for effect, wearer in effects.items():
            off = run_weighted_battle(_disable(units, wearer, effect),
                                      PHASE1_LINEUPS[label], profile, seed=seed)
            if off["outcome"] not in ("ally_victory", "enemy_victory"):
                raise RuntimeError("Incomplete counterfactual")
            rows.append((effect, seed, int(baseline["outcome"] == "ally_victory"),
                         int(off["outcome"] == "ally_victory"),
                         baseline["hpi_attribution"]["enabled_by_actor"].get(wearer, 0),
                         baseline["hpi_attribution"]["hpi_by_actor"].get(wearer, 0),
                         baseline["hpi_attribution"]["enemy_hp_removed"] -
                         off["hpi_attribution"]["enemy_hp_removed"]))
    return rows


def run_validation(seeds=DEFAULT_SEEDS, workers=1):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    teams = list(combinations(sorted(CHARACTER_FACTORIES), 4))
    jobs = [(team, label, profile, seeds) for team in teams
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    start = perf_counter()
    if workers == 1:
        batches = list(map(_group, jobs))
    else:
        with ProcessPoolExecutor(workers) as pool:
            batches = list(pool.map(_group, jobs))
    data = defaultdict(list)
    for batch in batches:
        for row in batch:
            data[row[0]].append(row[1:])
    results = {}
    for effect, rows in data.items():
        by_seed = defaultdict(list)
        for seed, on, off, _, _, _ in rows:
            by_seed[seed].append(100 * (on - off))
        deltas = [mean(by_seed[s]) for s in seeds]
        center = mean(deltas)
        margin = 1.96 * stdev(deltas) / sqrt(len(deltas)) if len(deltas) > 1 else None
        results[effect] = {
            "paired_battles": len(rows),
            "win_rate_delta_pp": round(center, 2),
            "paired_seed_approx_95_interval_pp": (
                [round(center - margin, 2), round(center + margin, 2)] if margin is not None else None),
            "mean_wearer_enabled_hpi_in_baseline": round(mean(r[3] for r in rows), 2),
            "mean_wearer_total_hpi_in_baseline": round(mean(r[4] for r in rows), 2),
            "mean_team_enemy_hp_removed_delta": round(mean(r[5] for r in rows), 2),
        }
    return {"seeds": seeds, "workers": workers, "effects": results,
            "wall_seconds": round(perf_counter() - start, 3),
            "scope": "One effect removed at a time with stats and other mechanics retained. "
                     "Enabled HPI includes all sources of the wearer's credit. "
                     "Branch outcomes can diverge and do not establish an HPI conversion rate."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers())
    args = parser.parse_args()
    print(json.dumps(run_validation(range(args.start_seed, args.start_seed + args.seed_count),
                                    args.workers), indent=2))
