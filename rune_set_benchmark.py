"""Compare Phase 1 Rune Sets at fixed stats, one wearer at a time."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json

from rating_report import PHASE1_LINEUPS, PHASE1_ROSTER
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from runes import Rune, STAT_NAMES, equip_runes
from utility_benchmark import PAIRS
from battle_executor import default_workers

ELIGIBLE = {
    "amplify": ("soul", "dawn", "dylan", "luna"),
    "recycle": ("soul", "dawn", "dylan", "luna"),
    "aftermath": ("dylan", "luna"),
    "unity": ("dawn",),
    "dark_matter": ("soul", "dawn", "dylan", "luna"),
    "eternal_sun": ("soul", "dawn", "dylan", "luna"),
}


def configurations():
    yield ("control", "none", "none", 0)
    for name, wearers in ELIGIBLE.items():
        for wearer in wearers:
            for strength in (50, 100):
                yield (f"{name}.{wearer}.{strength}", name, wearer, strength)


def _run_group(job):
    config, label, enemies, profile, seeds = job
    _, name, wearer, strength = config
    wins = 0
    hpi = defaultdict(int)
    for rotation in range(len(STAT_NAMES)):
        group = [seed for seed in seeds if seed % len(STAT_NAMES) == rotation]
        if not group:
            continue
        team = []
        for factory in PHASE1_ROSTER:
            unit = factory()
            keys = ([name] * (4 if strength == 100 else 2)
                    if unit.unit_id == wearer else [])
            keys += [f"blank_{i}" for i in range(4 - len(keys))]
            runes = [Rune(key, tuple(STAT_NAMES[(i + rotation) % len(STAT_NAMES)] for i in pair))
                     for key, pair in zip(keys, PAIRS)]
            team.append(equip_runes(unit, runes).unit)
        for seed in group:
            result = run_weighted_battle(team, enemies, profile, seed=seed)
            if result["outcome"] not in ("ally_victory", "enemy_victory"):
                raise RuntimeError(f"Incomplete battle {config[0]} {label} {profile} {seed}")
            wins += result["outcome"] == "ally_victory"
            for uid, value in result["hpi_attribution"]["hpi_by_actor"].items():
                hpi[uid] += value
    return config[0], label, encounter_tier(enemies), profile, wins, len(seeds), dict(hpi)


def run_set_benchmark(seeds=DEFAULT_SEEDS, workers=1):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    configs = list(configurations())
    jobs = [(config, label, enemies, profile, seeds)
            for config in configs for label, enemies in PHASE1_LINEUPS.items()
            for profile in TEST_PROFILES]
    results = {key: {"set": name, "wearer": wearer, "strength": strength,
                     "tiers": {}, "lineups": {}}
               for key, name, wearer, strength in configs}

    def collect(rows):
        for key, label, tier, profile, wins, count, hpi in rows:
            result = results[key]
            result["lineups"].setdefault(label, {})[profile] = {"wins": wins, "battles": count}
            row = result["tiers"].setdefault(tier, {"wins": 0, "battles": 0, "hpi_sum": {}})
            row["wins"] += wins
            row["battles"] += count
            for uid, value in hpi.items():
                row["hpi_sum"][uid] = row["hpi_sum"].get(uid, 0) + value

    if workers == 1:
        collect(map(_run_group, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            collect(pool.map(_run_group, jobs))
    for result in results.values():
        for row in result["tiers"].values():
            count = row["battles"]
            row["win_rate_percent"] = round(100 * row["wins"] / count, 2)
            row["mean_hpi_by_actor"] = {uid: round(value / count, 2)
                                        for uid, value in row.pop("hpi_sum").items()}
    return {"seeds": seeds, "stats": "Four Runes per ally, stat pairs rotated by seed modulo five",
            "method": "One eligible wearer at a time; other stats fixed; HPI enabled",
            "timing": "Cooldown blocks next N full wearer turns, including stunned turns",
            "configurations": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers())
    args = parser.parse_args()
    if args.seed_count < 1 or args.workers < 1:
        parser.error("Seed count and workers must be positive")
    print(json.dumps(run_set_benchmark(range(args.start_seed, args.start_seed + args.seed_count),
                                       args.workers), indent=2))


if __name__ == "__main__":
    main()
