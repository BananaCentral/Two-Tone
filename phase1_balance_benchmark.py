"""Run shared Phase 1 character and Rune battles, with up to five teams per wearer."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from fractions import Fraction
import json
from pathlib import Path
from statistics import mean

from balance_cache import cached_batch, prepare_cache
from content_tags import formation_rank, suggest_teams, validate_profiles
from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS, score_rating
from rating_runner import TEST_PROFILES, run_weighted_battle
from reference_quota import run_reference_battle
from rune_mixed_benchmark import configurations
from rune_benchmark import encounter_tier
from runes import balanced_runes, equip_runes
from rune_synergy import recommend_team, stat_preferences, synergy_runes
from two_tone import round_value
from utility_benchmark import SETS, equipped_team

FULL_TEST_SEEDS = tuple(range(10))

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


def _reference_batch(job, *, cache=None):
    label, profile, seeds = job

    def compute(seed):
        result = run_reference_battle(PHASE1_LINEUPS[label], profile, seed=seed,
                                      reference_runes=balanced_runes(["stat_only"] * 4, seed))
        if result["outcome"] == "turn_limit":
            raise RuntimeError("Incomplete reference battle")
        return sum(result["quota_by_member"].values())

    values = cached_batch(cache, ["reference", label, profile], seeds, compute)
    return label, sum(values)


def _combat_batch(job, *, cache=None, detailed_rune_hpi=False):
    team, wearer, sets, label, profile, seeds = job
    need_hpi = wearer is None or detailed_rune_hpi

    def compute(seed):
        allies = equipped_team(team, seed)
        if wearer is not None:
            index = team.index(wearer)
            allies[index] = equip_runes(CHARACTER_FACTORIES[wearer](),
                                        balanced_runes(sets, seed)).unit
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile,
                                     seed=seed, outcome_only=not need_hpi)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete battle")
        hpi = result["hpi_attribution"]["hpi_by_actor"] if need_hpi else {}
        return [result["outcome"] == "ally_victory", hpi]

    values = cached_batch(cache, ["combat", team, wearer, sets, label, profile, need_hpi],
                          seeds, compute)
    hpi = dict.fromkeys(team, 0) if need_hpi else {}
    for _, actors in values:
        for name in hpi:
            hpi[name] += actors.get(name, 0)
    return team, wearer, sets, label, sum(win for win, _ in values), len(seeds), hpi


def _map(function, jobs, workers):
    if workers == 1:
        yield from map(function, jobs)
    else:
        with ProcessPoolExecutor(workers) as pool:
            yield from pool.map(function, jobs)


def run_exhaustive_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=5, *,
                cache_path=None, detailed_rune_hpi=False):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    cache = prepare_cache(cache_path) if cache_path is not None else None
    contexts = formation_contexts(max_formations)
    if any(not group for group in contexts.values()):
        raise ValueError("Each character needs a connected four-person tag formation")
    teams = sorted({team for group in contexts.values() for team in group})
    builds = [(key, wearer, sets) for key, wearer, sets in configurations() if sets]
    results = {key: {"wearer": wearer, "sets": list(sets), "tiers": {}, "by_team": {}}
               for key, wearer, sets in builds}
    baselines = {name: {"battles": 0, "wins": 0, "hpi": 0} for name in contexts}
    baseline_keys = {name: next(key for key, wearer, sets in builds
                                if wearer == name and tuple(sets) == (SETS[name],) * 4)
                     for name in contexts}
    # Baselines are shared by all four members and their matching full-set builds.
    jobs = [(team, None, (), label, profile, seeds) for team in teams
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    for key, wearer, sets in builds:
        if key == baseline_keys[wearer]:
            continue
        for team in contexts[wearer]:
            for label in PHASE1_LINEUPS:
                for profile in TEST_PROFILES:
                    jobs.append((team, wearer, sets, label, profile, seeds))
    build_keys = {(wearer, tuple(sets)): key for key, wearer, sets in builds}

    def record(key, team, label, wins, count, hpi):
        row = results[key]
        tier = encounter_tier(PHASE1_LINEUPS[label])
        stats = row["tiers"].setdefault(tier, {"wins": 0, "battles": 0, "hpi_sum_by_actor": {}})
        stats["wins"] += wins
        stats["battles"] += count
        for uid, value in hpi.items():
            stats["hpi_sum_by_actor"][uid] = stats["hpi_sum_by_actor"].get(uid, 0) + value
        team_key = ",".join(team)
        team_stats = row["by_team"].setdefault(team_key, {"wins": 0, "battles": 0, "wearer_hpi": 0 if hpi else None})
        team_stats["wins"] += wins
        team_stats["battles"] += count
        if hpi:
            team_stats["wearer_hpi"] += hpi.get(row["wearer"], 0)

    for team, wearer, sets, label, wins, count, hpi in _map(partial(_combat_batch, cache=cache, detailed_rune_hpi=detailed_rune_hpi)
                                                                  if cache or detailed_rune_hpi else _combat_batch, jobs, workers):
        if wearer is None:
            for name in team:
                if team not in contexts[name]:
                    continue
                base = baselines[name]
                base["wins"] += wins
                base["battles"] += count
                base["hpi"] += hpi.get(name, 0)
                record(baseline_keys[name], team, label, wins, count, hpi)
        else:
            record(build_keys[wearer, tuple(sets)], team, label, wins, count, hpi)

    for row in results.values():
        for stats in row["tiers"].values():
            count = stats["battles"]
            stats["win_rate_percent"] = round(100 * stats["wins"] / count, 2)
            stats["mean_hpi_by_actor"] = {
                uid: round(value / count, 2) for uid, value in stats["hpi_sum_by_actor"].items()}
        row["elite_boss_win_percent"] = round(mean(
            row["tiers"][tier]["win_rate_percent"] for tier in ("elite", "boss")), 2)

    jobs = [(label, profile, seeds) for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    sums = dict.fromkeys(PHASE1_LINEUPS, 0)
    for label, total in _map(partial(_reference_batch, cache=cache) if cache else _reference_batch, jobs, workers):
        sums[label] += total
    quotas = {label: round_value(Fraction(total, 4 * len(seeds) * len(TEST_PROFILES)))
              for label, total in sums.items()}
    quota = round_value(Fraction(sum(quotas.values()), len(quotas)))
    ratings = {}
    for name, base in baselines.items():
        candidates = [(key, row) for key, row in results.items() if row["wearer"] == name]
        key, best = max(candidates, key=lambda item: item[1]["elite_boss_win_percent"])
        hpi = round_value(Fraction(base["hpi"], base["battles"]))
        win_rate = round_value(Fraction(100 * base["wins"], base["battles"]))
        ratings[name] = {"actual_hpi": hpi, "quota": quota, **score_rating(hpi, quota, win_rate),
                         "formation_count": len(contexts[name]),
                         "best_rune": {"build": key, "sets": best["sets"],
                                       "rune_rating": best["elite_boss_win_percent"],
                                       "elite_win_rate": best["tiers"]["elite"]["win_rate_percent"],
                                       "boss_win_rate": best["tiers"]["boss"]["win_rate_percent"]}}
    return {"seeds": seeds, "reference_quota": quota, "lineup_quotas": quotas,
            "formations": contexts, "baseline_loadouts": SETS,
            "character_ratings": ratings,
            "rune_results": {"seeds": seeds, "formations": contexts,
                             "configurations": results},
            "method": "Character ratings average standard-loadout battles across distinct teams. Rune ratings average Elite and Boss wins across each wearer's same teams. Other allies retain standard loadouts."}


def _synergy_batch(job, *, cache=None):
    team, loadouts, label, profile, seeds = job

    def compute(seed):
        allies = [equip_runes(CHARACTER_FACTORIES[name](),
                              synergy_runes(name, loadouts[name], seed)).unit
                  for name in team]
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile, seed=seed)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete synergy battle")
        return [result["outcome"] == "ally_victory", result["hpi_attribution"]["hpi_by_actor"]]

    values = cached_batch(cache, ["all", "synergy", team, loadouts, label, profile], seeds, compute)
    return team, loadouts, label, sum(win for win, _ in values), len(seeds), {
        name: sum(hpi.get(name, 0) for _, hpi in values) for name in team}


def run_recommended_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=5, *,
                cache_path=None, detailed_rune_hpi=False, exhaustive_runes=False):
    if exhaustive_runes:
        return run_exhaustive_balance(seeds, workers, max_formations, cache_path=cache_path,
                                      detailed_rune_hpi=detailed_rune_hpi)
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide unique seeds and a positive worker count")
    cache = prepare_cache(cache_path) if cache_path is not None else None
    contexts = formation_contexts(max_formations)
    if any(not group for group in contexts.values()):
        raise ValueError("Each character needs a connected four-person team")
    teams = sorted({team for group in contexts.values() for team in group})
    loadouts = {team: recommend_team(team) for team in teams}
    jobs = [(team, loadouts[team], label, profile, seeds) for team in teams
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    results = {}
    totals = {name: {"wins": 0, "hpi": 0, "battles": 0} for name in contexts}
    for team, sets_by_name, label, wins, count, hpi in _map(partial(_synergy_batch, cache=cache), jobs, workers):
        tier = encounter_tier(PHASE1_LINEUPS[label])
        for name in team:
            if team not in contexts[name]:
                continue
            total = totals[name]
            total["wins"] += wins
            total["hpi"] += hpi[name]
            total["battles"] += count
            sets = sets_by_name[name]
            build = "+".join(dict.fromkeys(sets))
            key = f"{name}.{build}"
            row = results.setdefault(key, {"wearer": name, "sets": list(sets), "tiers": {}, "by_team": {}})
            stats = row["tiers"].setdefault(tier, {"wins": 0, "battles": 0, "hpi_sum_by_actor": {}})
            stats["wins"] += wins
            stats["battles"] += count
            for uid, value in hpi.items():
                stats["hpi_sum_by_actor"][uid] = stats["hpi_sum_by_actor"].get(uid, 0) + value
            team_row = row["by_team"].setdefault(",".join(team), {"wins": 0, "battles": 0, "wearer_hpi": 0})
            team_row["wins"] += wins
            team_row["battles"] += count
            team_row["wearer_hpi"] += hpi[name]

    for row in results.values():
        for stats in row["tiers"].values():
            count = stats["battles"]
            stats["win_rate_percent"] = round(100 * stats["wins"] / count, 2)
            stats["mean_hpi_by_actor"] = {uid: round(v / count, 2)
                                          for uid, v in stats["hpi_sum_by_actor"].items()}
        row["elite_boss_win_percent"] = round(mean(
            row["tiers"][tier]["win_rate_percent"] for tier in ("elite", "boss")), 2)

    sums = dict.fromkeys(PHASE1_LINEUPS, 0)
    for label, value in _map(partial(_reference_batch, cache=cache), [
            (label, profile, seeds) for label in PHASE1_LINEUPS for profile in TEST_PROFILES], workers):
        sums[label] += value
    quotas = {label: round_value(Fraction(total, 4 * len(seeds) * len(TEST_PROFILES)))
              for label, total in sums.items()}
    quota = round_value(Fraction(sum(quotas.values()), len(quotas)))
    ratings = {}
    for name, total in totals.items():
        candidates = [(key, row) for key, row in results.items() if row["wearer"] == name]
        # Representative build is the most frequently selected one.
        key, best = min(candidates, key=lambda item: (-len(item[1]["by_team"]), item[0]))
        hpi = round_value(Fraction(total["hpi"], total["battles"]))
        win = round_value(Fraction(100 * total["wins"], total["battles"]))
        ratings[name] = {"actual_hpi": hpi, "quota": quota, **score_rating(hpi, quota, win),
                         "formation_count": len(contexts[name]),
                         "best_rune": {"build": key, "sets": best["sets"],
                                       "selected_team_count": len(best["by_team"]),
                                       "rune_rating": best["elite_boss_win_percent"],
                                       "elite_win_rate": best["tiers"]["elite"]["win_rate_percent"],
                                       "boss_win_rate": best["tiers"]["boss"]["win_rate_percent"]}}
    team_loadouts = {",".join(t): v for t, v in loadouts.items()}
    stat_priorities = {name: sorted(stat_preferences(name)) for name in contexts}
    return {"seeds": seeds, "reference_quota": quota, "lineup_quotas": quotas,
            "formations": contexts, "team_loadouts": team_loadouts, "stat_priorities": stat_priorities,
            "character_ratings": ratings,
            "rune_results": {"seeds": seeds, "formations": contexts, "configurations": results,
                             "team_loadouts": team_loadouts, "stat_priorities": stat_priorities},
            "method": "Each team equips synergy-selected full or mixed sets and kit-based stats. Rune scores cover only teams where that build was selected. The representative build is the most frequently selected."}


def run_balance(seeds=FULL_TEST_SEEDS, workers=1, max_formations=5, *,
                cache_path=None, stat_count=3, detailed_rune_hpi=False, exhaustive_runes=False):
    """Run the full benchmark once and return both character and Rune ratings."""
    if exhaustive_runes:
        return run_exhaustive_balance(seeds, workers, max_formations, cache_path=cache_path,
                                      detailed_rune_hpi=detailed_rune_hpi)
    from rune_shortlist_benchmark import run_shortlist
    return run_shortlist(seeds, workers, cache_path, stat_count, max_formations)


def view(report, name):
    if name == "character":
        return {key: report[key] for key in ("seeds", "reference_quota", "formations", "method")} | {
            "ratings": report["character_ratings"]}
    if name == "runes":
        return report["rune_results"]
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
    parser.add_argument("--detailed-rune-hpi", action="store_true",
                        help="Also calculate HPI for every alternative Rune build")
    parser.add_argument("--exhaustive-runes", action="store_true",
                        help="Use the legacy exhaustive single-wearer comparison")
    args = parser.parse_args()
    if args.from_report:
        report = json.loads(args.from_report.read_text())
    else:
        if args.seed_count < 1 or args.workers < 1 or not 1 <= args.max_formations <= 5:
            parser.error("Seeds and workers must be positive and formations must be 1–5")
        seeds = range(args.start_seed, args.start_seed + args.seed_count)
        cache_path = None if args.no_cache else args.cache_path
        report = run_balance(seeds, args.workers, args.max_formations, cache_path=cache_path,
                             stat_count=args.stat_count, detailed_rune_hpi=args.detailed_rune_hpi,
                             exhaustive_runes=args.exhaustive_runes)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(view(report, args.view), indent=2))


if __name__ == "__main__":
    main()
