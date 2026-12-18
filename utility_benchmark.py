"""Measure the outcome sensitivity to individual support and Rune effects.

This supplements HPI. A paired win-rate difference is not HP Influence and
must not be added to HPI. Each trial reruns combat with one effect disabled.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from itertools import combinations
import json
from math import sqrt
from statistics import mean, stdev

from battle_executor import BattleExecutor, default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES
from runes import balanced_runes, equip_runes

# The loadouts used in the balanced Phase 1 pilot. All four Rune stats rotate
# together across seeds, so every stat appears equally often in a 5-seed block.
SETS = {"soul": "amplify", "dawn": "unity", "dylan": "aftermath",
        "luna": "dark_matter", "logan": "unity", "tsunade": "aftermath", "lily": "aftermath"}
EFFECTS = {"dawn.investment_passive": "dawn",
           "dawn.investment_ultimate": "dawn",
           "dawn.investment_ultimate.advance": "dawn",
           "dawn.investment_ultimate.energy": "dawn",
           "dawn.investment_ultimate.sp": "dawn", **{
    f"rune.{name}.{wearer}": wearer for wearer, name in SETS.items()
}}


def benchmark_runes(unit_id, wearer, sets, seed):
    """Keep teammates in active standard sets during a wearer's Rune comparison."""
    if unit_id == wearer:
        keys = list(sets)
        keys.extend(f"stat_only_{i}" for i in range(4 - len(keys)))
    else:
        keys = [SETS[unit_id]] * 4
    return balanced_runes(keys, seed)


def equipped_team(team, seed, disabled=None):
    units = []
    for name in team:
        runes = balanced_runes([SETS[name]] * 4, seed)
        unit = equip_runes(CHARACTER_FACTORIES[name](), runes).unit
        if disabled and EFFECTS[disabled] == name:
            mechanic = "rune." + SETS[name] if disabled.startswith("rune.") else disabled
            unit = replace(unit, disabled_mechanics=(mechanic,))
        units.append(unit)
    return units


def _interval(values):
    center = mean(values)
    if len(values) < 2:
        return None
    margin = 1.96 * stdev(values) / sqrt(len(values))
    return [round(center - margin, 2), round(center + margin, 2)]


def _trials(team, seeds, executor, disabled=None):
    results = {}
    # Group by rotation to preserve the same equipped stats in both runs.
    for rotation in range(5):
        group = [seed for seed in seeds if seed % 5 == rotation]
        if not group:
            continue
        units = equipped_team(team, group[0], disabled)
        for label, enemies in PHASE1_LINEUPS.items():
            for profile in TEST_PROFILES:
                for row in executor.weighted(units, enemies, profile, group):
                    if row["outcome"] not in ("ally_victory", "enemy_victory"):
                        raise RuntimeError("Incomplete utility benchmark battle")
                    key = (label, profile, row["seed"])
                    results[key] = (int(row["outcome"] == "ally_victory"),
                                    row["enemy_hp_removed"],
                                    row["hpi_attribution"]["hpi_by_actor"])
    return results


def run_utility_benchmark(seeds=DEFAULT_SEEDS, workers=1, effects=None):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    selected = tuple(EFFECTS if effects is None else effects)
    if not selected or len(set(selected)) != len(selected) or any(e not in EFFECTS for e in selected):
        raise ValueError("Provide distinct, known effects")
    teams = list(combinations(sorted(CHARACTER_FACTORIES), 4))
    baselines = {}
    results = {}
    with BattleExecutor(workers) as executor:
        for team in teams:
            baselines[team] = _trials(team, seeds, executor)
        for effect in selected:
            wearer = EFFECTS[effect]
            win_deltas = {seed: [] for seed in seeds}
            hp_deltas = []
            actor_deltas = []
            by_tier = {}
            wins_on = wins_off = count = 0
            for team in teams:
                if wearer not in team:
                    continue
                off = _trials(team, seeds, executor, effect)
                for key, (win, hp, hpi) in baselines[team].items():
                    off_win, off_hp, off_hpi = off[key]
                    wins_on += win
                    wins_off += off_win
                    count += 1
                    win_deltas[key[2]].append(100 * (win - off_win))
                    hp_deltas.append(hp - off_hp)
                    actor_deltas.append(hpi.get(wearer, 0) - off_hpi.get(wearer, 0))
                    kinds = PHASE1_LINEUPS[key[0]]
                    tier = "boss" if "bear" in kinds else (
                        "elite" if "tiger" in kinds or "unicorn" in kinds else "grunt")
                    row = by_tier.setdefault(tier, [0, 0])
                    row[0] += win - off_win
                    row[1] += 1
            paired = [mean(win_deltas[seed]) for seed in seeds]
            results[effect] = {
                "wearer": wearer, "paired_battles": count,
                "wins_enabled": wins_on, "wins_disabled": wins_off,
                "win_rate_enabled_percent": round(100 * wins_on / count, 2),
                "win_rate_disabled_percent": round(100 * wins_off / count, 2),
                "win_rate_delta_pp": round(mean(paired), 2),
                "paired_seed_approx_95_interval_pp": _interval(paired),
                "win_rate_delta_pp_by_tier": {k: round(100 * v[0] / v[1], 2)
                                               for k, v in by_tier.items()},
                "mean_enemy_hp_removed_delta": round(mean(hp_deltas), 2),
                "mean_wearer_hpi_delta": round(mean(actor_deltas), 2),
            }
    return {"seeds": seeds, "sets": SETS, "teams": len(teams),
            "method": "One effect disabled at a time, same team, stats and seed. "
                      "Intervals cluster by seed and are exploratory. "
                      "Win-rate deltas are separate from HPI.",
            "effects": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--effect", action="append", choices=tuple(EFFECTS),
                        help="Test only the named effect; may be repeated")
    args = parser.parse_args()
    if args.seed_count < 1 or args.workers < 1:
        parser.error("Seed count and workers must be positive")
    print(json.dumps(run_utility_benchmark(
        range(args.start_seed, args.start_seed + args.seed_count), args.workers,
        args.effect), indent=2))


if __name__ == "__main__":
    main()
