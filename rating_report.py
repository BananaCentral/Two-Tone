"""Calculate Phase 1 team-context character ratings from seeded battles."""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from math import sqrt
from typing import Any, Iterable

from battle_executor import BattleExecutor, default_workers
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_grunt_suite
from reference_quota import run_reference_grunt_suite
from two_tone import UnitSpec, dawn_spec, dylan_spec, logan_spec, lily_spec, luna_spec, round_value, soul_spec, tsunade_spec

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
CHARACTER_FACTORIES = {factory().character: factory for factory in (*PHASE1_ROSTER, logan_spec, tsunade_spec, lily_spec)}


def mean(values: Iterable[Fraction | int]) -> Fraction:
    values = list(values)
    if not values:
        raise ValueError("Cannot average an empty set")
    return sum(values, Fraction(0)) / len(values)


def score_rating(actual_hpi: int, quota: int, win_rate: int) -> dict[str, int]:
    if quota <= 0 or actual_hpi < 0 or not 0 <= win_rate <= 100:
        raise ValueError("Invalid rating inputs")
    hpi_score = round_value(min(Fraction(100), Fraction(50 * actual_hpi, quota)))
    return {"hpi_score": hpi_score, "win_rate": win_rate,
            "overall_rating": round_value(Fraction(hpi_score + win_rate, 2))}


def _paired_interval(values: list[Fraction]) -> list[float] | None:
    if len(values) < 2:
        return None
    center = mean(values)
    se = sqrt(float(sum((v - center) ** 2 for v in values) /
                    (len(values) * (len(values) - 1))))
    return [round(max(0.0, float(center) - 1.96 * se), 2),
            round(float(center) + 1.96 * se, 2)]


def evaluate_team(allies: Iterable[UnitSpec], lineups: dict[str, tuple[str, ...]],
                  seeds: Iterable[int] = DEFAULT_SEEDS, *, workers: int = 1) -> dict[str, Any]:
    """Evaluate a team with deterministic serial or parallel execution."""
    with BattleExecutor(workers) as executor:
        return _evaluate_team(allies, lineups, seeds, executor=executor)


def _evaluate_team(allies: Iterable[UnitSpec], lineups: dict[str, tuple[str, ...]],
                   seeds: Iterable[int], *, executor) -> dict[str, Any]:
    """Evaluate one complete team, weighting lineups and profiles equally."""
    team, seed_list = list(allies), list(seeds)
    if len(team) != 4 or len({u.unit_id for u in team}) != 4:
        raise ValueError("A rating team requires four distinct unit IDs")
    if not lineups or not seed_list or len(set(seed_list)) != len(seed_list):
        raise ValueError("Provide lineups and unique seeds")
    ids = [u.unit_id for u in team]
    hpi_samples = {uid: [] for uid in ids}
    win_samples = []
    quotas = []
    details = {}
    unassigned_samples = []
    paired_hpi = {uid: [Fraction(0) for _ in seed_list] for uid in ids}
    paired_wins = [Fraction(0) for _ in seed_list]
    for label, kinds in lineups.items():
        reference = run_reference_grunt_suite(kinds, seed_list, executor=executor)
        quotas.append(reference["hpi_quota"])
        suite = run_grunt_suite(team, kinds, seed_list, include_trials=True, executor=executor)
        profile_details = {}
        for profile in TEST_PROFILES:
            row = suite["profiles"][profile]
            if row["incomplete_battles"] or row["completed_battles"] != len(seed_list):
                raise RuntimeError(f"Incomplete benchmark: {label}, {profile}")
            if row["pending_hpi_mechanisms"]:
                raise RuntimeError(f"Unresolved HPI: {label}, {profile}: "
                                   f"{row['pending_hpi_mechanisms']}")
            trials = row["trials"]
            unassigned = mean(t["hpi_attribution"]["unassigned"] for t in trials)
            unassigned_samples.append(unassigned)
            for uid in ids:
                hpi_samples[uid].append(mean(
                    t["hpi_attribution"]["hpi_by_actor"].get(uid, 0) for t in trials))
                for index, trial in enumerate(trials):
                    paired_hpi[uid][index] += trial["hpi_attribution"]["hpi_by_actor"].get(uid, 0)
            for index, trial in enumerate(trials):
                paired_wins[index] += 100 * (trial["outcome"] == "ally_victory")
            win_samples.append(Fraction(100 * row["wins"], len(trials)))
            profile_details[profile] = {
                "completed_battles": len(trials), "wins": row["wins"],
                "mean_unassigned_hpi": round(float(unassigned), 2),
                "win_rate_95_percent_wilson_interval": row["win_rate_95_percent_wilson_interval"],
                "mean_hpi_by_actor": {
                    uid: round(float(hpi_samples[uid][-1]), 2) for uid in ids},
                "mean_defensive_metrics_by_actor": row["mean_defensive_metrics_by_actor"],
            }
        details[label] = {"enemies": list(kinds), "hpi_quota": reference["hpi_quota"],
                          "profiles": profile_details}
    quota = round_value(mean(quotas))
    exact_win_rate = mean(win_samples)
    win_rate = round_value(exact_win_rate)
    ratings = {}
    contexts = len(win_samples)
    for uid in ids:
        actual = round_value(mean(hpi_samples[uid]))
        ratings[uid] = {"actual_hpi": actual, "hpi_quota": quota,
                        "mean_hpi": round(float(mean(hpi_samples[uid])), 2),
                        "mean_hpi_exact": str(mean(hpi_samples[uid])),
                        "paired_seed_hpi_approx_95_interval": _paired_interval(
                            [v / contexts for v in paired_hpi[uid]]),
                        **score_rating(actual, quota, win_rate)}
    win_interval = _paired_interval([v / contexts for v in paired_wins])
    if win_interval is not None:
        win_interval[1] = min(100.0, win_interval[1])
    return {"ratings": ratings, "lineups": details,
            "team_ids": sorted(ids), "win_rate_exact": str(exact_win_rate),
            "benchmark": {"lineups": {k: list(v) for k, v in lineups.items()},
                          "seeds": seed_list, "profiles": list(TEST_PROFILES)},
            "hpi_quota": quota,
            "mean_unassigned_hpi": round(float(mean(unassigned_samples)), 2),
            "paired_seed_win_rate_approx_95_interval": win_interval,
            "seed_count": len(seed_list), "seeds": seed_list,
            "completed_battles": len(seed_list) * len(lineups) * len(TEST_PROFILES)}



def aggregate_team_ratings(teams: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Weight each tested composition equally for each participating character."""
    teams = list(teams)
    if not teams:
        raise ValueError("Provide at least one team report")
    compositions = [tuple(team["team_ids"]) for team in teams]
    if len(set(compositions)) != len(compositions):
        raise ValueError("Duplicate team compositions")
    if any(team["benchmark"] != teams[0]["benchmark"] for team in teams[1:]):
        raise ValueError("Team reports must use the same benchmark configuration")
    quotas = {team["hpi_quota"] for team in teams}
    if len(quotas) != 1:
        raise ValueError("Team reports must use the same benchmark quota")
    quota = quotas.pop()
    contexts: dict[str, list[tuple[Fraction, Fraction]]] = {}
    for team in teams:
        for uid, row in team["ratings"].items():
            contexts.setdefault(uid, []).append((
                Fraction(row["mean_hpi_exact"]), Fraction(team["win_rate_exact"])))
    result = {}
    for uid, samples in sorted(contexts.items()):
        actual = round_value(mean(hpi for hpi, _ in samples))
        win_rate = round_value(mean(win for _, win in samples))
        result[uid] = {"actual_hpi": actual, "hpi_quota": quota,
                       "team_contexts": len(samples),
                       **score_rating(actual, quota, win_rate)}
    return result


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
