"""Rate all Phase 1 teams with balanced Rune stats and turn-wide Ultimate checks."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from itertools import combinations
import json

from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS, score_rating
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from reference_quota import run_reference_battle
from runes import Rune, STAT_NAMES
from two_tone import round_value
from utility_benchmark import PAIRS, equipped_team


def _batch(job):
    team, label, profile, seeds = job
    enemies = PHASE1_LINEUPS[label]
    wins = 0
    hpi = {name: 0 for name in team}
    quota = 0
    for seed in seeds:
        if not team:
            rotation = seed % 5
            runes = [Rune("stat_only", tuple(STAT_NAMES[(i + rotation) % 5] for i in pair))
                     for pair in PAIRS]
            row = run_reference_battle(enemies, profile, seed=seed, reference_runes=runes)
            if row["outcome"] == "turn_limit":
                raise RuntimeError("Incomplete reference battle")
            quota += sum(row["quota_by_member"].values())
        else:
            row = run_weighted_battle(equipped_team(team, seed), enemies, profile, seed=seed)
            if row["outcome"] not in ("ally_victory", "enemy_victory"):
                raise RuntimeError("Incomplete battle")
            if row["hpi_attribution"]["pending_mechanisms"]:
                raise RuntimeError("Unresolved HPI attribution")
            wins += row["outcome"] == "ally_victory"
            for name in team:
                hpi[name] += row["hpi_attribution"]["hpi_by_actor"].get(name, 0)
    return team, label, profile, wins, hpi, quota


def run_benchmark(seeds=DEFAULT_SEEDS, workers=1):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    teams = list(combinations(sorted(CHARACTER_FACTORIES), 4))
    jobs = [(team, label, profile, seeds) for team in [(), *teams]
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    if workers == 1:
        rows = list(map(_batch, jobs))
    else:
        with ProcessPoolExecutor(workers) as pool:
            rows = list(pool.map(_batch, jobs))
    reference = {label: 0 for label in PHASE1_LINEUPS}
    totals = {team: {"wins": 0, "hpi": {n: 0 for n in team}} for team in teams}
    for team, label, profile, wins, hpi, quota in rows:
        if not team:
            reference[label] += quota
        else:
            totals[team]["wins"] += wins
            for name, value in hpi.items():
                totals[team]["hpi"][name] += value
    trials = len(seeds) * len(PHASE1_LINEUPS) * len(TEST_PROFILES)
    quotas = {label: round_value(Fraction(value, 4 * len(seeds) * len(TEST_PROFILES)))
              for label, value in reference.items()}
    quota = round_value(Fraction(sum(quotas.values()), len(quotas)))
    ratings = {}
    for name in sorted(CHARACTER_FACTORIES):
        contexts = [totals[t] for t in teams if name in t]
        actual = round_value(sum((Fraction(c["hpi"][name], trials) for c in contexts),
                                 Fraction()) / len(contexts))
        win_rate = round_value(sum((Fraction(100 * c["wins"], trials) for c in contexts),
                                   Fraction()) / len(contexts))
        ratings[name] = {"actual_hpi": actual, "quota": quota,
                         **score_rating(actual, quota, win_rate)}
    return {"seeds": seeds, "reference_quota": quota, "lineup_quotas": quotas,
            "ratings": ratings, "teams": [
                {"team": t, "battles": trials, **totals[t]} for t in teams]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(run_benchmark(range(args.start_seed, args.start_seed + args.seed_count),
                                   args.workers), indent=2))
