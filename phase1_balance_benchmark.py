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
from rating_runner import DEFAULT_SEEDS

FULL_TEST_SEEDS = tuple(range(100))

DEFAULT_REPORT = Path(__file__).parent / "Reports/phase1-unified-balance.json"


def _linear_pool(roster, ranked, target, *, cap=None, team_count=None):
    """Solve the larger exact team selection problem with SciPy when available."""
    try:
        import numpy as np
        from scipy.optimize import Bounds, LinearConstraint, milp
    except ImportError:
        return None
    team_count = team_count if team_count is not None else ceil(target * len(roster) / 4)
    if not ranked:
        return ()
    incidence = np.array([[int(name in team) for team, _ in ranked] for name in roster])
    matrix = np.vstack((incidence, np.ones(len(ranked))))
    lower = np.array([target] * len(roster) + [team_count])
    upper = np.array([min(target + 1, cap) if cap is not None else target + 1] * len(roster) + [team_count])
    result = milp(c=-np.array([score for _, score in ranked], dtype=float),
                  integrality=np.ones(len(ranked)), bounds=Bounds(0, 1),
                  constraints=LinearConstraint(matrix, lower, upper),
                  options={"mip_rel_gap": 0})
    if result.status == 2:
        return ()
    if not result.success:
        return None
    return tuple(team for (team, _), selected in zip(ranked, result.x) if selected > 0.5)


def _search_pool(roster, ranked, target, *, cap=None, team_count=None):
    """Exact branch-and-bound search for larger rosters."""
    slots = target * len(roster)
    team_count = team_count if team_count is not None else ceil(slots / 4)
    extra = team_count * 4 - slots
    indexes = {name: i for i, name in enumerate(roster)}
    ordered = sorted(enumerate(ranked), key=lambda item: (-item[1][1], item[0]))
    teams = [tuple(indexes[n] for n in row[0]) for _, row in ordered]
    scores = [row[1] for _, row in ordered]
    size = len(teams)
    prefix = [0]
    for score in scores:
        prefix.append(prefix[-1] + score)
    suffix = [[0] * len(roster) for _ in range(size + 1)]
    for pos in range(size - 1, -1, -1):
        suffix[pos] = suffix[pos + 1].copy()
        for member in teams[pos]:
            suffix[pos][member] += 1
    counts = [0] * len(roster)
    best_score = None
    best = ()
    seen = {}

    def search(pos, chosen, score, overflow):
        nonlocal best_score, best
        needed = team_count - len(chosen)
        if not needed:
            if min(counts) >= target and (best_score is None or score > best_score):
                best_score, best = score, tuple(chosen)
            return
        if size - pos < needed:
            return
        if best_score is not None and score + prefix[pos + needed] - prefix[pos] <= best_score:
            return
        if any(counts[i] + suffix[pos][i] < target for i in range(len(roster))):
            return
        key = (pos, tuple(counts))
        if seen.get(key, float("-inf")) >= score:
            return
        seen[key] = score
        members = teams[pos]
        new_overflow = overflow + sum(counts[i] >= target for i in members)
        ceiling = min(target + 1, cap) if cap is not None else target + 1
        if new_overflow <= extra and all(counts[i] < ceiling for i in members):
            for i in members:
                counts[i] += 1
            chosen.append(ordered[pos][0])
            search(pos + 1, chosen, score + scores[pos], new_overflow)
            chosen.pop()
            for i in members:
                counts[i] -= 1
        search(pos + 1, chosen, score, overflow)

    search(0, [], 0, 0)
    return tuple(ranked[i][0] for i in sorted(best))


@lru_cache(maxsize=32)
def _optimal_pool(roster, ranked, target):
    """Choose the fewest teams covering the target, maximizing total synergy."""
    if len(roster) >= 9:
        solution = _linear_pool(roster, ranked, target)
        if solution is not None:
            return solution
        return _search_pool(roster, ranked, target)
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


def _balanced_pool_fallback(roster, ranked, target, cap, team_count):
    """Find a balanced pool without SciPy, then improve it by single-team swaps."""
    import random
    rng = random.Random(0)
    indexes = {name: i for i, name in enumerate(roster)}
    teams = [tuple(indexes[name] for name in team) for team, _ in ranked]
    scores = [score for _, score in ranked]
    best, best_score = (), float("-inf")
    for _ in range(256):
        counts = [0] * len(roster)
        chosen, available = [], set(range(len(teams)))
        while len(chosen) < team_count:
            eligible = [i for i in sorted(available) if all(counts[j] < cap for j in teams[i])]
            if not eligible:
                break
            # Favor underrepresented members, with deterministic seeded restarts.
            i = max(eligible, key=lambda i: (
                -sum(counts[j] for j in teams[i]) + rng.random() * 3, scores[i]))
            chosen.append(i)
            available.remove(i)
            for j in teams[i]:
                counts[j] += 1
        if len(chosen) != team_count or min(counts) < target or max(counts) > target + 1:
            continue
        # Preserve the appearance bounds while improving total synergy.
        improved = True
        while improved:
            improved = False
            for old in sorted(chosen, key=lambda i: (scores[i], i)):
                for new in sorted(available, key=lambda i: (-scores[i], i)):
                    if scores[new] <= scores[old]:
                        break
                    next_counts = counts.copy()
                    for j in teams[old]:
                        next_counts[j] -= 1
                    for j in teams[new]:
                        next_counts[j] += 1
                    if min(next_counts) >= target and max(next_counts) <= min(cap, target + 1):
                        chosen.remove(old)
                        chosen.append(new)
                        available.remove(new)
                        available.add(old)
                        counts = next_counts
                        improved = True
                        break
                if improved:
                    break
        score = sum(scores[i] for i in chosen)
        if score > best_score:
            best_score, best = score, tuple(sorted(chosen))
    return tuple(ranked[i][0] for i in best)


@lru_cache(maxsize=32)
def _capped_pool(roster, ranked, cap):
    """Maximize distinct teams, balance appearances, then maximize synergy."""
    for team_count in range(min(len(ranked), cap * len(roster) // 4), 0, -1):
        target = (team_count * 4) // len(roster)
        solution = _linear_pool(roster, ranked, target, cap=cap, team_count=team_count)
        if solution is None:
            if len(roster) >= 9:
                solution = _balanced_pool_fallback(roster, ranked, target, cap, team_count)
            else:
                solution = _search_pool(roster, ranked, target, cap=cap, team_count=team_count)
        if solution:
            return solution
    return ()


def formation_contexts(max_formations=7):
    """Select a shared synergy-maximizing pool and rate every member in each team."""
    if not 1 <= max_formations <= 7:
        raise ValueError("Maximum formations must be between 1 and 7")
    validate_profiles()
    roster = sorted(CHARACTER_FACTORIES)
    if len(roster) < 4:
        return {name: [] for name in roster}
    ranked = suggest_teams(size=4, candidates=roster, connected_only=True)
    contexts = {name: [] for name in roster}
    ranked_data = tuple((row["team"], row["score"]) for row in ranked)
    if max_formations >= 6:
        pool = _capped_pool(tuple(roster), ranked_data, max_formations)
    else:
        # Preserve historical selection for comparisons with earlier reports.
        pool = ()
        target = max_formations
        while target > 0 and not pool:
            pool = _optimal_pool(tuple(roster), ranked_data, target)
            if not pool:
                target -= 1
    for name in roster:
        contexts[name] = [team for team in pool if name in team]
    return contexts


def cached_formation_contexts(max_formations, cache):
    """Reuse the exact selected pool until source or solver versions change."""
    if cache is None:
        return formation_contexts(max_formations)
    from contextlib import closing
    from importlib.metadata import PackageNotFoundError, version
    import hashlib
    import sqlite3

    def installed_version(package):
        try:
            return version(package)
        except PackageNotFoundError:
            return None

    identity = (cache[1]["all"], max_formations,
                installed_version("scipy"), installed_version("numpy"))
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    with closing(sqlite3.connect(cache[0], timeout=60)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS formation_plans "
                   "(key TEXT PRIMARY KEY, plan TEXT NOT NULL)")
        row = db.execute("SELECT plan FROM formation_plans WHERE key=?", (key,)).fetchone()
        if row:
            return {name: [tuple(team) for team in teams]
                    for name, teams in json.loads(row[0]).items()}
        plan = formation_contexts(max_formations)
        with db:
            db.execute("INSERT OR REPLACE INTO formation_plans VALUES (?, ?)",
                       (key, json.dumps(plan)))
        return plan


def run_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=7, *,
                cache_path=None, stat_count=3, full_sets_only=False, batch_size=64):
    """Run the full benchmark once and return character and Rune ratings."""
    from rune_shortlist_benchmark import run_shortlist
    return run_shortlist(seeds, workers, cache_path, stat_count, max_formations,
                         full_sets_only=full_sets_only, batch_size=batch_size)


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
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--autotune", action="store_true",
                        help="Calibrate worker count and batch size using sample battles")
    parser.add_argument("--python-only", action="store_true",
                        help="Use the Python engine without building the native accelerator")
    parser.add_argument("--seed-count", type=int, default=len(FULL_TEST_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    parser.add_argument("--max-formations", type=int, default=7,
                        help="Formation budget per character (six and seven use a strict cap)")
    parser.add_argument("--stat-count", type=int, choices=(1, 2, 3), default=3,
                        help="Number of distinct stat allocations per Rune build")
    parser.add_argument("--view", choices=("all", "character", "runes"), default=default_view)
    parser.add_argument("--from-report", type=Path, help="Render saved results without running battles")
    parser.add_argument("--output", type=Path, default=default_report)
    parser.add_argument("--cache-path", type=Path, default=Path(".cache/equal-stat-shortlist.sqlite3"))
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    if args.workers is None:
        if args.autotune:
            from battle_executor import available_workers
            args.workers = min(32, available_workers())
        else:
            args.workers = default_workers()
    if args.from_report:
        report = json.loads(args.from_report.read_text())
    else:
        if args.seed_count < 2 or args.workers < 1 or not 1 <= args.max_formations <= 7:
            parser.error("At least two seeds and a positive worker count are required and formations must be 1–7")
        from cython_bootstrap import ensure_cython
        ensure_cython(python_only=args.python_only)
        seeds = range(args.start_seed, args.start_seed + args.seed_count)
        cache_path = None if args.no_cache else args.cache_path
        workers, batch_size = args.workers, 64
        if args.autotune:
            from benchmark_tuning import tune_execution
            workers, batch_size = tune_execution(workers)
        report = run_balance(seeds, workers, args.max_formations, cache_path=cache_path,
                             stat_count=args.stat_count, full_sets_only=full_sets_only,
                             batch_size=batch_size)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(view(report, "all"), indent=2) + "\n")
    print(json.dumps(view(report, args.view), indent=2))


if __name__ == "__main__":
    main()

