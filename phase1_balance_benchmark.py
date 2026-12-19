"""Run shared Phase 1 character and Rune battles with a target of five teams per wearer."""
import argparse
from functools import lru_cache
import json
from math import ceil
from pathlib import Path

from content_tags import suggest_teams, validate_profiles
from battle_executor import default_workers
from rating_report import (CHARACTER_FACTORIES, ranked_character_ratings, character_rating_table,
                           with_best_full_runes)

FULL_TEST_SEEDS = tuple(range(20))

DEFAULT_REPORT = Path(__file__).parent / "Reports/phase1-unified-balance.json"


@lru_cache(maxsize=32)
def _optimal_pool(roster, ranked, target):
    """Choose the fewest teams covering the target, maximizing total synergy."""
    slots = target * len(roster)
    team_count = ceil(slots / 4)
    extra = team_count * 4 - slots
    indexes = {name: i for i, name in enumerate(roster)}
    # For each appearance count, retain the highest-scoring distinct team set.
    states = {(0,) * len(roster): (0, ())}
    for index, (team, score) in enumerate(ranked):
        members = tuple(indexes[name] for name in team)
        updates = {}
        for counts, (total, chosen) in states.items():
            if len(chosen) >= team_count:
                continue
            next_counts = list(counts)
            for member in members:
                next_counts[member] += 1
            if max(next_counts) > target + 1 or sum(
                    max(0, count - target) for count in next_counts) > extra:
                continue
            key = tuple(next_counts)
            candidate = (total + score, chosen + (index,))
            previous = updates.get(key, states.get(key))
            if previous is None or candidate[0] > previous[0] or (
                    candidate[0] == previous[0] and candidate[1] < previous[1]):
                updates[key] = candidate
        states.update(updates)
    feasible = [(score, chosen) for counts, (score, chosen) in states.items()
                if len(chosen) == team_count and min(counts) >= target]
    if not feasible:
        return ()
    _, chosen = min(feasible, key=lambda item: (-item[0], item[1]))
    return tuple(ranked[index][0] for index in chosen)


def formation_contexts(max_formations=5):
    """Select a shared synergy-maximizing pool and rate every member in each team."""
    if not 1 <= max_formations <= 5:
        raise ValueError("Maximum formations must be between 1 and 5")
    validate_profiles()
    roster = sorted(CHARACTER_FACTORIES)
    if len(roster) < 4:
        return {name: [] for name in roster}
    ranked = suggest_teams(size=4, candidates=roster, connected_only=True)
    contexts = {name: [] for name in roster}
    ranked_data = tuple((row["team"], row["score"]) for row in ranked)
    pool = ()
    target = max_formations
    while target > 0 and not pool:
        pool = _optimal_pool(tuple(roster), ranked_data, target)
        if not pool:
            target -= 1
    for name in roster:
        contexts[name] = [team for team in pool if name in team]
    return contexts


def run_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=5, *,
                cache_path=None, stat_count=3, full_sets_only=False):
    """Run the full benchmark once and return character and Rune ratings."""
    from rune_shortlist_benchmark import run_shortlist
    return run_shortlist(seeds, workers, cache_path, stat_count, max_formations,
                         full_sets_only=full_sets_only)


def _without_tier_scores(value):
    """Keep public reports focused on overall win rate, including older reports."""
    if isinstance(value, dict):
        hidden = {"tier_results", "elite_boss_win_rate", "elite_boss_win_percent"}
        return {k: _without_tier_scores(v) for k, v in value.items() if k not in hidden}
    if isinstance(value, (list, tuple)):
        return [_without_tier_scores(v) for v in value]
    return value


def view(report, name):
    """Present current or saved benchmark ratings in descending win-rate order."""
    from rune_shortlist_benchmark import rune_configurations_by_win_rate, rune_rating_table
    report = dict(report)
    report.pop("joint_validation", None)
    if "character_ratings" in report:
        report["character_ratings"] = ranked_character_ratings(report["character_ratings"])
    if "rune_results" in report:
        runes = dict(report["rune_results"])
        configs = rune_configurations_by_win_rate(runes["configurations"])
        runes["configurations"] = configs
        runes["ratings"] = rune_rating_table(configs)
        coverage = ("Every shortlisted build covers the same formations for its wearer."
                    if runes.get("shared_shortlist") else "Builds can have different formation coverage.")
        runes["method"] = "Overall win rate across all encounters, scored using independent seeds. " + coverage
        report["rune_results"] = runes
        if report.get("test_type") == "character_performance" and "character_ratings" in report:
            report["character_ratings"] = with_best_full_runes(report["character_ratings"], runes["ratings"])
    report = _without_tier_scores(report)
    if name == "character":
        return {"seeds": report["scoring_seeds"],
                "method": "Overall win rate across all encounters on independent scoring seeds.",
                "ratings": character_rating_table(report["character_ratings"])}
    if name == "runes":
        runes = report["rune_results"]
        return {"seeds": runes["seeds"], "method": runes["method"], "ratings": runes["ratings"]}
    return report


def main(default_view="all", *, full_sets_only=False, default_report=DEFAULT_REPORT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--seed-count", type=int, default=len(FULL_TEST_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--max-formations", type=int, default=5,
                        help="Target appearances per character; unavoidable extras also count")
    parser.add_argument("--stat-count", type=int, choices=(1, 2, 3), default=3,
                        help="Number of distinct stat allocations per Rune build")
    parser.add_argument("--view", choices=("all", "character", "runes"), default=default_view)
    parser.add_argument("--from-report", type=Path, help="Render saved results without running battles")
    parser.add_argument("--output", type=Path, default=default_report)
    parser.add_argument("--cache-path", type=Path, default=Path(".cache/equal-stat-shortlist.sqlite3"))
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    if args.from_report:
        report = json.loads(args.from_report.read_text())
    else:
        if args.seed_count < 2 or args.workers < 1 or not 1 <= args.max_formations <= 5:
            parser.error("At least two seeds and a positive worker count are required and formations must be 1–5")
        seeds = range(args.start_seed, args.start_seed + args.seed_count)
        cache_path = None if args.no_cache else args.cache_path
        report = run_balance(seeds, args.workers, args.max_formations, cache_path=cache_path,
                             stat_count=args.stat_count, full_sets_only=full_sets_only)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(view(report, "all"), indent=2) + "\n")
    print(json.dumps(view(report, args.view), indent=2))


if __name__ == "__main__":
    main()
