"""Calculate Phase 1 team-context character ratings from seeded battles."""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from typing import Any, Iterable

from battle_executor import BattleExecutor, default_workers
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_grunt_suite
from two_tone import UnitSpec, aurora_spec, angel_spec, dawn_spec, dylan_spec, logan_spec, lily_spec, luna_spec, soul_spec, tsunade_spec, shade_spec

PHASE1_LINEUPS = {
    "monkeys": ("monkey",) * 5,
    "goblins": ("goblin",) * 5,
    "slimes": ("slime",) * 5,
    "tiger_unicorn_monkey_goblin": ("tiger", "unicorn", "monkey", "goblin"),
    "tiger_unicorn_goblin_slime": ("tiger", "unicorn", "goblin", "slime"),
    "tiger_unicorn_slime_monkey": ("tiger", "unicorn", "slime", "monkey"),
    "bear_tiger_monkey_goblin": ("bear", "tiger", "monkey", "goblin"),
    "bear_unicorn_goblin_slime": ("bear", "unicorn", "goblin", "slime"),
    "bear_tiger_slime_monkey": ("bear", "tiger", "slime", "monkey"),
}
PHASE1_ROSTER = (soul_spec, dawn_spec, dylan_spec, luna_spec)
CHARACTER_FACTORIES = {factory().character: factory for factory in (*PHASE1_ROSTER, logan_spec, tsunade_spec, lily_spec, angel_spec, aurora_spec, shade_spec)}


def rank_ratings(ratings, field="win_rate"):
    """Order published ratings by descending win rate, then by name."""
    return dict(sorted(ratings.items(), key=lambda item: (
        item[1].get(field) is None,
        -(item[1].get(field) or 0),
        item[0],
    )))


def ranked_character_ratings(ratings):
    """Keep character details while adding the overall win-rate rank."""
    return {name: {**row, "rank": rank}
            for rank, (name, row) in enumerate(rank_ratings(ratings).items(), 1)}


def character_rating_table(ratings):
    """Match the compact Rune ratings view using overall win rate."""
    return {name: {key: row[key] for key in ("rank", "win_rate", "wins", "battles", "formation_count",
                                            "best_rune_set", "best_rune_win_rate")
                   if key in row}
            for name, row in ranked_character_ratings(ratings).items()}


def with_best_full_runes(ratings, rune_ratings):
    """Attach each wearer's highest observed full-set win rate."""
    result = {}
    for name, row in ratings.items():
        candidates = [r for r in rune_ratings.values()
                      if r["wearer"] == name and len(r["sets"]) == 4
                      and len(set(r["sets"])) == 1 and r.get("battles", 0) > 0]
        best = min(candidates, key=lambda r: (
            -Fraction(r["wins"], r["battles"]), r["sets"][0])) if candidates else None
        result[name] = {**row, "best_rune_set": best["sets"][0] if best else None,
                        "best_rune_win_rate": best["win_rate"] if best else None}
    return result


def evaluate_team(allies: Iterable[UnitSpec], lineups: dict[str, tuple[str, ...]],
                  seeds: Iterable[int] = DEFAULT_SEEDS, *, workers: int = 1) -> dict[str, Any]:
    """Evaluate a complete team using its observed win rate."""
    with BattleExecutor(workers) as executor:
        return _evaluate_team(allies, lineups, seeds, executor=executor)


def _evaluate_team(allies, lineups, seeds, *, executor):
    team, seeds = list(allies), list(seeds)
    if len(team) != 4 or len({u.unit_id for u in team}) != 4:
        raise ValueError("A rating team requires four distinct unit IDs")
    if not lineups or not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Provide lineups and unique seeds")
    details = {}
    wins = count = 0
    for label, kinds in lineups.items():
        suite = run_grunt_suite(team, kinds, seeds, executor=executor)
        profiles = suite["profiles"]
        for row in profiles.values():
            if row["incomplete_battles"]:
                raise RuntimeError(f"Incomplete benchmark: {label}")
            wins += row["wins"]
            count += row["completed_battles"]
        details[label] = {"enemies": list(kinds), "profiles": profiles}
    rate = round(100 * wins / count, 2)
    rating = {"win_rate": rate, "overall_rating": rate, "wins": wins, "battles": count}
    return {"ratings": rank_ratings({u.unit_id: dict(rating) for u in team}), "lineups": details,
            "team_ids": sorted(u.unit_id for u in team),
            "benchmark": {"lineups": {k: list(v) for k, v in lineups.items()},
                          "seeds": seeds, "profiles": list(TEST_PROFILES)},
            "seed_count": len(seeds), "seeds": seeds, "completed_battles": count}


def aggregate_team_ratings(teams):
    """Weight each tested team equally for each participating character."""
    teams = list(teams)
    if not teams:
        raise ValueError("Provide at least one team report")
    if len({tuple(t["team_ids"]) for t in teams}) != len(teams):
        raise ValueError("Duplicate team compositions")
    if any(t["benchmark"] != teams[0]["benchmark"] for t in teams[1:]):
        raise ValueError("Team reports must use the same benchmark configuration")
    contexts = {}
    for team in teams:
        for name, row in team["ratings"].items():
            contexts.setdefault(name, []).append(row["win_rate"])
    return rank_ratings({name: {"win_rate": round(sum(values) / len(values), 2),
                                "overall_rating": round(sum(values) / len(values), 2),
                                "team_contexts": len(values)} for name, values in contexts.items()})


def run_phase1(seeds: Iterable[int] = DEFAULT_SEEDS, *, workers: int = 1,
               team: Iterable[str] | None = None) -> dict[str, Any]:
    names = list(team) if team is not None else [factory().character for factory in PHASE1_ROSTER]
    if len(names) != 4 or len(set(names)) != 4 or any(n not in CHARACTER_FACTORIES for n in names):
        raise ValueError("Select four distinct Phase 1 characters")
    return evaluate_team([CHARACTER_FACTORIES[name]() for name in names], PHASE1_LINEUPS, seeds,
                         workers=workers)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=default_workers(),
                        help="process workers (1 for serial)")
    parser.add_argument("--team", nargs=4, choices=sorted(CHARACTER_FACTORIES),
                        help="four distinct characters to rate")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.seed_count < 1:
        parser.error("--seed-count must be positive")
    if args.team and len(set(args.team)) != 4:
        parser.error("--team requires four distinct characters")
    print(json.dumps(run_phase1(range(args.start_seed, args.start_seed + args.seed_count),
                                workers=args.workers, team=args.team),
                     indent=2))


if __name__ == "__main__":
    main()
