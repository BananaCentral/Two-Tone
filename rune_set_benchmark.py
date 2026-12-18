"""Compare Phase 1 Rune Sets at fixed stats, one wearer at a time."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json

from rating_report import PHASE1_LINEUPS, PHASE1_ROSTER
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from runes import STAT_NAMES, balanced_runes, equip_runes
from battle_executor import default_workers
from utility_benchmark import benchmark_runes

ELIGIBLE = {
    "amplify": ("soul", "dawn", "dylan", "luna"),
    "recycle": ("soul", "dawn", "dylan", "luna"),
    "aftermath": ("dylan", "luna"),
    "unity": ("dawn",),
    "dark_matter": ("soul", "dawn", "dylan", "luna"),
    "eternal_sun": ("soul", "dawn", "dylan", "luna"),
    "thorns": ("soul", "dawn", "dylan", "luna"),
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
            keys = [name] * (4 if strength == 100 else 2) if unit.unit_id == wearer else []
            runes = benchmark_runes(unit.unit_id, wearer, keys, rotation)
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
            "method": "One eligible wearer at a time; teammates use active standard Rune sets; HPI enabled",
            "timing": "Cooldown blocks next N full wearer turns, including stunned turns",
            "configurations": results}


def main():
    from phase1_balance_benchmark import main as balance_main
    balance_main(default_view="runes")


if __name__ == "__main__":
    main()
