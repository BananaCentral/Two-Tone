"""Rate all Phase 1 teams with balanced Rune stats and turn-wide Ultimate checks."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json

from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS, rank_ratings
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from runes import STAT_TRIPLES
from utility_benchmark import SETS, equipped_team
from rune_benchmark import encounter_tier


def _batch(job):
    team, label, profile, seeds = job
    wins = 0
    for seed in seeds:
        row = run_weighted_battle(equipped_team(team, seed), PHASE1_LINEUPS[label],
                                  profile, seed=seed, outcome_only=True)
        if row["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete battle")
        wins += row["outcome"] == "ally_victory"
    return team, label, wins, len(seeds)


def run_benchmark(seeds=DEFAULT_SEEDS, workers=1, rune_report=None):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    teams = list(combinations(sorted(CHARACTER_FACTORIES), 4))
    jobs = [(team, label, profile, seeds) for team in teams
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    totals = {team: {"wins": 0, "battles": 0, "by_lineup": {}} for team in teams}
    def collect(rows):
        for team, label, wins, count in rows:
            total = totals[team]
            total["wins"] += wins
            total["battles"] += count
            row = total["by_lineup"].setdefault(label, {"wins": 0, "battles": 0})
            row["wins"] += wins
            row["battles"] += count
    if workers == 1:
        collect(map(_batch, jobs))
    else:
        with ProcessPoolExecutor(workers) as pool:
            collect(pool.map(_batch, jobs))
    ratings, ratings_by_tier = {}, {}
    for name in sorted(CHARACTER_FACTORIES):
        contexts = [totals[t] for t in teams if name in t]
        def rating(rows):
            wins = sum(r["wins"] for r in rows)
            count = sum(r["battles"] for r in rows)
            rate = round(100 * wins / count, 2)
            return {"win_rate": rate, "overall_rating": rate, "wins": wins, "battles": count}
        ratings[name] = rating(contexts)
        ratings_by_tier[name] = {tier: rating([
            row for c in contexts for label, row in c["by_lineup"].items()
            if encounter_tier(PHASE1_LINEUPS[label]) == tier])
            for tier in ("grunt", "elite", "boss")}
    return {"seeds": seeds, "rune_sets": SETS, "stat_triples": STAT_TRIPLES,
            "ratings_by_tier": ratings_by_tier, "ratings": rank_ratings(ratings),
            "teams": [{"team": t, **totals[t]} for t in teams]}


if __name__ == "__main__":
    from phase1_balance_benchmark import main as balance_main
    balance_main(default_view="character")
