"""Run shared Phase 1 character and Rune battles, with up to five teams per wearer."""
import argparse
import json
from pathlib import Path

from content_tags import formation_rank, suggest_teams, validate_profiles
from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, ranked_character_ratings, character_rating_table

FULL_TEST_SEEDS = tuple(range(20))

DEFAULT_REPORT = Path(__file__).parent / "Reports/phase1-unified-balance.json"


def formation_contexts(max_formations=5):
    """Select connected teams while spreading character appearances across contexts."""
    if not 1 <= max_formations <= 5:
        raise ValueError("Maximum formations must be between 1 and 5")
    validate_profiles()
    roster = sorted(CHARACTER_FACTORIES)
    if len(roster) < 4:
        return {name: [] for name in roster}
    ranked = suggest_teams(size=4, candidates=roster, connected_only=True)
    contexts = {name: [] for name in roster}
    appearances = dict.fromkeys(roster, 0)
    for round_index in range(max_formations):
        # Rotate the first wearer to avoid a permanent alphabetical advantage.
        order = roster[round_index % len(roster):] + roster[:round_index % len(roster)]
        for name in order:
            candidates = [row for row in ranked
                          if name in row["team"] and row["team"] not in contexts[name]]
            if not candidates:
                continue
            best = min(candidates, key=lambda row: (
                sum(appearances[member] for member in row["team"]), formation_rank(row)))
            contexts[name].append(best["team"])
            for member in best["team"]:
                appearances[member] += 1
    return contexts


def run_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=5, *,
                cache_path=None, stat_count=3):
    """Run the full benchmark once and return character and Rune ratings."""
    from rune_shortlist_benchmark import run_shortlist
    return run_shortlist(seeds, workers, cache_path, stat_count, max_formations)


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
        runes["method"] = ("Overall win rate across all encounters, scored using independent seeds. "
                           "Builds can have different formation coverage.")
        report["rune_results"] = runes
    report = _without_tier_scores(report)
    if name == "character":
        return {"seeds": report["scoring_seeds"],
                "method": "Overall win rate across all encounters on independent scoring seeds.",
                "ratings": character_rating_table(report["character_ratings"])}
    if name == "runes":
        runes = report["rune_results"]
        return {"seeds": runes["seeds"], "method": runes["method"], "ratings": runes["ratings"]}
    return report


def main(default_view="all"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--seed-count", type=int, default=len(FULL_TEST_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--max-formations", type=int, default=5)
    parser.add_argument("--stat-count", type=int, choices=(1, 2, 3), default=3,
                        help="Number of distinct stat allocations per Rune build")
    parser.add_argument("--view", choices=("all", "character", "runes"), default=default_view)
    parser.add_argument("--from-report", type=Path, help="Render saved results without running battles")
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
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
                             stat_count=args.stat_count)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(view(report, "all"), indent=2) + "\n")
    print(json.dumps(view(report, args.view), indent=2))


if __name__ == "__main__":
    main()
