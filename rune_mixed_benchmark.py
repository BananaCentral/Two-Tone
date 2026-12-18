"""Compare four-piece and two-plus-two Rune Sets with paired battles."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from statistics import mean, stdev

from battle_executor import default_workers
from rating_report import PHASE1_LINEUPS, PHASE1_ROSTER
from two_tone import lily_spec, logan_spec, tsunade_spec
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from rune_set_benchmark import ELIGIBLE
from runes import balanced_runes, equip_runes

MIXED_ELIGIBLE = {
    name: (*wearers, "logan") if name in {
        "amplify", "recycle", "unity", "dark_matter", "eternal_sun"
    } else wearers
    for name, wearers in ELIGIBLE.items()
}
# Tsunade can use attack, skill and ultimate runes.
for name in ("amplify", "recycle", "aftermath", "dark_matter", "eternal_sun"):
    MIXED_ELIGIBLE[name] = (*MIXED_ELIGIBLE[name], "tsunade", "lily")


def configurations():
    yield ("control", "none", ())
    yield ("logan.control", "logan", ())
    yield ("tsunade.control", "tsunade", ())
    yield ("lily.control", "lily", ())
    for wearer in ("soul", "dawn", "dylan", "luna", "logan", "tsunade", "lily"):
        eligible = [name for name, wearers in MIXED_ELIGIBLE.items() if wearer in wearers]
        for name in eligible:
            yield (f"{wearer}.{name}", wearer, (name,) * 4)
        for first, second in combinations(eligible, 2):
            yield (f"{wearer}.{first}+{second}", wearer, (first, first, second, second))


def _group(job):
    config, label, enemies, profile, seeds = job
    key, wearer, sets = config
    outcomes = []
    hpi = defaultdict(int)
    for seed in seeds:
        team = []
        roster = ((*PHASE1_ROSTER[:3], logan_spec) if wearer == "logan" else
                  (*PHASE1_ROSTER[:3], tsunade_spec) if wearer == "tsunade" else
                  (*PHASE1_ROSTER[:3], lily_spec) if wearer == "lily" else PHASE1_ROSTER)
        for factory in roster:
            unit = factory()
            ids = sets if unit.unit_id == wearer and sets else ("blank_0", "blank_1", "blank_2", "blank_3")
            team.append(equip_runes(unit, balanced_runes(ids, seed)).unit)
        result = run_weighted_battle(team, enemies, profile, seed=seed)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError(f"Incomplete battle {key} {label} {profile} {seed}")
        outcomes.append(result["outcome"] == "ally_victory")
        for uid, value in result["hpi_attribution"]["hpi_by_actor"].items():
            hpi[uid] += value
    return key, label, encounter_tier(enemies), profile, outcomes, dict(hpi)


def run_mixed_benchmark(seeds=DEFAULT_SEEDS, workers=1, *, include_totals=False):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    configs = list(configurations())
    results = {key: {"wearer": wearer, "sets": list(sets), "tiers": {},
                     "lineups": {}, "score_by_seed": [0] * len(seeds)}
               for key, wearer, sets in configs}
    jobs = [(config, label, enemies, profile, seeds)
            for config in configs for label, enemies in PHASE1_LINEUPS.items()
            for profile in TEST_PROFILES]

    def collect(rows):
        for key, label, tier, profile, outcomes, hpi in rows:
            result = results[key]
            result["lineups"].setdefault(label, {})[profile] = {
                "wins": sum(outcomes), "battles": len(seeds)}
            row = result["tiers"].setdefault(tier, {"wins": 0, "battles": 0, "hpi_sum": {}})
            row["wins"] += sum(outcomes)
            row["battles"] += len(seeds)
            for uid, value in hpi.items():
                row["hpi_sum"][uid] = row["hpi_sum"].get(uid, 0) + value
            if tier in ("elite", "boss"):
                for i, win in enumerate(outcomes):
                    result["score_by_seed"][i] += int(win)

    if workers == 1:
        collect(map(_group, jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            collect(pool.map(_group, jobs))
    opportunities = sum(1 for enemies in PHASE1_LINEUPS.values()
                        if encounter_tier(enemies) in ("elite", "boss")) * len(TEST_PROFILES)
    for result in results.values():
        result["score_by_seed"] = [100 * wins / opportunities for wins in result["score_by_seed"]]
        result["elite_boss_win_percent"] = round(mean(result["score_by_seed"]), 2)
        for row in result["tiers"].values():
            count = row["battles"]
            row["win_rate_percent"] = round(100 * row["wins"] / count, 2)
            hpi_sum = row.pop("hpi_sum")
            row["mean_hpi_by_actor"] = {uid: round(value / count, 2)
                                        for uid, value in hpi_sum.items()}
            if include_totals:
                row["hpi_sum_by_actor"] = hpi_sum
    comparisons = []
    for key, wearer, sets in configs:
        if len(set(sets)) != 2:
            continue
        for name in sorted(set(sets)):
            full = f"{wearer}.{name}"
            differences = [a - b for a, b in zip(results[key]["score_by_seed"],
                                                  results[full]["score_by_seed"])]
            delta = mean(differences)
            margin = 1.96 * stdev(differences) / len(seeds) ** 0.5 if len(seeds) > 1 else None
            comparisons.append({"mixed": key, "full": full, "difference_pp": round(delta, 2),
                                "paired_approx_95_interval_pp": (
                                    [round(delta - margin, 2), round(delta + margin, 2)]
                                    if margin is not None else None)})
    for result in results.values():
        del result["score_by_seed"]
    return {"seeds": seeds, "stats": "Balanced main and substats rotate by seed across five stats",
            "method": "One wearer at a time; HPI enabled; equal Elite and Boss lineup weights",
            "interval_note": "Exploratory paired seed intervals, unadjusted for multiple comparisons",
            "configurations": results, "comparisons": comparisons}


def main():
    from phase1_balance_benchmark import main as balance_main
    balance_main(default_view="runes")


if __name__ == "__main__":
    main()
