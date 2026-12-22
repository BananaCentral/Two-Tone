"""Compare four-Rune stat builds against Phase 1 encounters.

This stat-only benchmark excludes set effects. Use rune_set_benchmark.py for active sets.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from typing import Iterable

from battle_executor import BattleExecutor, default_workers
from rating_report import PHASE1_LINEUPS, PHASE1_ROSTER
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from runes import Rune, equip_runes


def _distinct_fixture_mains(runes):
    """Assign distinct mains to the fixed benchmark pieces."""
    used = set()
    result = []
    for rune in runes:
        stats = list(rune.stats)
        index = next(i for i, stat in enumerate(stats) if stat not in used)
        stats[0], stats[index] = stats[index], stats[0]
        used.add(stats[0])
        result.append(Rune(rune.set_id, tuple(stats)))
    return tuple(result)


BUILD_RUNES = {
    "unequipped": (),
    "critical_offense": (Rune("A", ("attack", "critical_chance", "speed", "hp")),) * 4,
    "critical_defense": (Rune("A", ("hp", "critical_chance", "physical_defense", "attack")),) * 4,
    "hp_attack_speed": (Rune("A", ("hp", "attack", "speed", "physical_defense")),) * 4,
    "hp_speed_defense": (Rune("A", ("hp", "speed", "physical_defense", "attack")),) * 4,
    "attack_speed_defense": (Rune("A", ("attack", "speed", "magical_defense", "hp")),) * 4,
    "hp_dual_defense": (Rune("A", ("hp", "physical_defense", "magical_defense", "attack")),) * 4,
    "mixed_offense": (Rune("A", ("hp", "attack", "speed", "physical_defense")),) * 2
                     + (Rune("A", ("attack", "speed", "magical_defense", "hp")),) * 2,
}
BUILD_RUNES = {name: _distinct_fixture_mains(runes) for name, runes in BUILD_RUNES.items()}


def encounter_tier(kinds: tuple[str, ...]) -> str:
    return "boss" if "bear" in kinds else "elite" if (
        "tiger" in kinds or "unicorn" in kinds) else "grunt"


def run_rune_benchmark(seeds: Iterable[int] = DEFAULT_SEEDS, *, workers: int = 1) -> dict:
    with BattleExecutor(workers) as executor:
        return _run_rune_benchmark(seeds, executor)


def _run_rune_benchmark(seeds: Iterable[int], executor) -> dict:
    seeds = list(seeds)
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Provide nonempty, unique seeds")
    results = {}
    for name, runes in BUILD_RUNES.items():
        equipped = [equip_runes(factory(), runes) for factory in PHASE1_ROSTER]
        team = [entry.unit for entry in equipped]
        totals = {tier: Counter() for tier in ("grunt", "elite", "boss")}
        lineups = {}
        for label, enemies in PHASE1_LINEUPS.items():
            tier = encounter_tier(enemies)
            profiles = {}
            for profile in TEST_PROFILES:
                wins = 0
                for row in executor.weighted(team, enemies, profile, seeds):
                    if row["outcome"] not in ("ally_victory", "enemy_victory"):
                        raise RuntimeError(f"Incomplete battle: {label}, {profile}, {row['seed']}")
                    wins += row["outcome"] == "ally_victory"
                profiles[profile] = {"wins": wins, "battles": len(seeds)}
                totals[tier]["wins"] += wins
                totals[tier]["battles"] += len(seeds)
            lineups[label] = profiles
        results[name] = {
            "bonuses_per_character": equipped[0].bonuses,
            "set_strengths_per_character": equipped[0].set_strengths,
            "tiers": {
                tier: {**dict(counts), "win_rate_percent": round(
                    100 * counts["wins"] / counts["battles"], 2)}
                for tier, counts in totals.items()},
            "lineups": lineups,
        }
    return {"rune_system": "four slots, three distinct 25% stats per Rune",
            "seeds": seeds, "set_effects_applied": False,
            "note": "All four characters use the same stat build. Set effects are excluded in this stat-only benchmark.",
            "builds": results}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers(),
                        help="process workers (1 for serial)")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.seed_count < 1:
        parser.error("--seed-count must be positive")
    print(json.dumps(run_rune_benchmark(range(args.start_seed, args.start_seed + args.seed_count), workers=args.workers),
                     indent=2))


if __name__ == "__main__":
    main()
