"""Audit HPI conservation and compact attribution on balanced Phase 1 battles.

This checks accounting and implementation equivalence. It does not establish
that fixed-path defensive credits are causal or capture enemy delays.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from time import perf_counter

from battle_executor import default_workers
from hpi_attribution import attribute_hpi
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from utility_benchmark import equipped_team


def _audit_group(job):
    team, label, profile, seeds, timing_seed = job
    totals = {"battles": 0, "damage_records": 0, "enemy_hp_removed": 0,
              "enabled_hpi": 0, "unassigned_hpi": 0, "timed_battles": 0,
              "delay_gated_actions": 0, "battles_with_delay_gates": 0,
              "full_attribution_seconds": 0.0, "compact_attribution_seconds": 0.0}
    for seed in seeds:
        row = run_weighted_battle(equipped_team(team, seed), PHASE1_LINEUPS[label],
                                  profile, seed=seed, include_events=True)
        if row["outcome"] not in ("ally_victory", "enemy_victory"):
            raise AssertionError("Incomplete battle")
        full = row["hpi_attribution"]
        if full["pending_mechanisms"]:
            raise AssertionError(full["pending_mechanisms"])
        for record in full["records"]:
            if record["direct"] + sum(record["enabled"].values()) + record["unassigned"] != record["applied"]:
                raise AssertionError("Event credit does not conserve HP")
        if sum(full["hpi_by_actor"].values()) + full["unassigned"] != full["enemy_hp_removed"]:
            raise AssertionError("Battle credit does not conserve HP")
        allies = team
        # Use the complete formation IDs, including enemies never hit.
        enemies = {f"{kind}_{i}" for i, kind in enumerate(PHASE1_LINEUPS[label], 1)}
        start = perf_counter()
        compact = attribute_hpi(row["events"], allies, enemies, include_records=False,
                                delay_action_gates=row["delay_action_gates"])
        compact_seconds = perf_counter() - start
        if compact != {**full, "records": []}:
            raise AssertionError("Compact attribution differs from full attribution")
        if seed == timing_seed:
            start = perf_counter()
            repeated = attribute_hpi(row["events"], allies, enemies,
                                     delay_action_gates=row["delay_action_gates"])
            full_seconds = perf_counter() - start
            if repeated != full:
                raise AssertionError("Full attribution is not deterministic")
            totals["timed_battles"] += 1
            totals["full_attribution_seconds"] += full_seconds
            totals["compact_attribution_seconds"] += compact_seconds
        totals["battles"] += 1
        totals["delay_gated_actions"] += len(row["delay_action_gates"])
        totals["battles_with_delay_gates"] += bool(row["delay_action_gates"])
        totals["damage_records"] += len(full["records"])
        totals["enemy_hp_removed"] += full["enemy_hp_removed"]
        totals["enabled_hpi"] += sum(full["enabled_by_actor"].values())
        totals["unassigned_hpi"] += full["unassigned"]
    return totals


def run_audit(seeds=DEFAULT_SEEDS, workers=1):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    teams = combinations(sorted(CHARACTER_FACTORIES), 4)
    jobs = [(team, label, profile, seeds, seeds[0]) for team in teams
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    start = perf_counter()
    if workers == 1:
        rows = list(map(_audit_group, jobs))
    else:
        with ProcessPoolExecutor(workers) as pool:
            rows = list(pool.map(_audit_group, jobs))
    total = {key: sum(row[key] for row in rows) for key in rows[0]}
    for key in ("full_attribution_seconds", "compact_attribution_seconds"):
        total[key] = round(total[key], 4)
    return {"seeds": seeds, "workers": workers, "totals": total,
            "audit_wall_seconds": round(perf_counter() - start, 3),
            "scope": "Accounting and compact/full equivalence on identical event traces. "
                     "Timing sums attribution time across workers for the first seed only. "
                     "This audit does not validate causal estimates for enemy delays."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers())
    args = parser.parse_args()
    print(json.dumps(run_audit(range(args.start_seed, args.start_seed + args.seed_count),
                               args.workers), indent=2))
