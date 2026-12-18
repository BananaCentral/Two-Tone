"""Compare standard and synergy Rune sets under both stat allocation methods."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from pathlib import Path

from phase1_balance_benchmark import _reference_batch, formation_contexts
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS, score_rating
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from rune_synergy import recommend_team, synergy_runes
from runes import balanced_runes, equip_runes
from two_tone import round_value
from utility_benchmark import SETS


def allocation(character, sets, seed, mode):
    if mode == "balanced":
        return balanced_runes(sets, seed)
    if mode == "targeted":
        return synergy_runes(character, sets, seed)
    raise ValueError("Unknown allocation mode")


def _batch(job):
    team, loadouts, mode, label, profile, seeds = job
    wins = 0
    hpi = dict.fromkeys(team, 0)
    for seed in seeds:
        allies = [equip_runes(CHARACTER_FACTORIES[name](),
                              allocation(name, loadouts[name], seed, mode)).unit
                  for name in team]
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile, seed=seed)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete comparison battle")
        wins += result["outcome"] == "ally_victory"
        for name, value in result["hpi_attribution"]["hpi_by_actor"].items():
            hpi[name] += value
    return team, wins, len(seeds), hpi


def compare(seeds=DEFAULT_SEEDS, workers=8):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide distinct seeds and a positive worker count")
    contexts = formation_contexts()
    teams = sorted({team for group in contexts.values() for team in group})
    loadouts = {
        "standard": {team: {n: (SETS[n],) * 4 for n in team} for team in teams},
        "synergy": {team: recommend_team(team) for team in teams},
    }
    results = {}
    with ProcessPoolExecutor(workers) as pool:
        references = list(pool.map(_reference_batch, [
            (label, profile, seeds) for label in PHASE1_LINEUPS for profile in TEST_PROFILES]))
        by_lineup = defaultdict(int)
        for label, total in references:
            by_lineup[label] += total
        quotas = [round_value(Fraction(total, 4 * len(seeds) * len(TEST_PROFILES)))
                  for total in by_lineup.values()]
        quota = round_value(Fraction(sum(quotas), len(quotas)))
        for set_mode, team_sets in loadouts.items():
            for stat_mode in ("balanced", "targeted"):
                jobs = [(team, team_sets[team], stat_mode, label, profile, seeds)
                        for team in teams for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
                totals = {n: [0, 0, 0] for n in contexts}
                for team, wins, count, hpi in pool.map(_batch, jobs):
                    for name in team:
                        if team in contexts[name]:
                            row = totals[name]
                            row[0] += wins
                            row[1] += count
                            row[2] += hpi[name]
                ratings = {}
                for name, (wins, count, hpi_sum) in totals.items():
                    hpi = round_value(Fraction(hpi_sum, count))
                    win = round_value(Fraction(100 * wins, count))
                    ratings[name] = {"actual_hpi": hpi, "quota": quota,
                                     **score_rating(hpi, quota, win)}
                results[f"{set_mode}_{stat_mode}"] = ratings
    return {"seeds": seeds, "formations": contexts, "reference_quota": quota,
            "conditions": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--output", type=Path,
                        default=Path("Reports/phase1-rune-allocation-comparison.json"))
    args = parser.parse_args()
    report = compare(range(args.seed_count), args.workers)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["conditions"], indent=2))
