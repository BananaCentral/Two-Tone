"""Test full and mixed Rune shortlists with independent scoring seeds."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from functools import lru_cache

from balance_cache import cached_batch, prepare_cache
from battle_executor import default_workers
from phase1_balance_benchmark import FULL_TEST_SEEDS, cached_formation_contexts
from rating_report import (CHARACTER_FACTORIES, PHASE1_LINEUPS, rank_ratings,
                           ranked_character_ratings, with_best_full_runes)
from rating_runner import TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from rune_synergy import (shared_ranked_sets, recommend_team, stat_shortlist, synergy_runes,
                          validate_allocation_rules)
from runes import Rune, STAT_NAMES, equip_runes


@lru_cache(maxsize=8192)
def _equipped_team(team, loadout_key, override, rotation):
    """Reuse immutable unit specs across encounter/profile batches in each worker."""
    loadouts = dict(loadout_key)
    allies = []
    for n in team:
        if override and n == override[0]:
            runes = [Rune(s, triple) for s, triple in zip(loadouts[n], override[1])]
        else:
            runes = synergy_runes(n, loadouts[n], rotation, team=team)
        allies.append(equip_runes(CHARACTER_FACTORIES[n](), runes).unit)
    return tuple(allies)


def _battle_values(team, loadouts, override, label, profile, seeds):
    """Run a batch without opening a cache connection for each seed."""
    loadout_key = tuple((n, tuple(loadouts[n])) for n in team)
    values = []
    for seed in seeds:
        allies = _equipped_team(team, loadout_key, override, seed % len(STAT_NAMES))
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile, seed=seed,
                                     outcome_only=True)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete shortlist battle")
        values.append(result["outcome"] == "ally_victory")
    return values


def _battle_batch(job):
    team, loadouts, override, label, profile, seeds, cache = job
    equipped_runes = {rune for name in team for rune in loadouts[name]}
    values = cached_batch(cache, ["win_only_v2", team, loadouts, override, label, profile],
                          seeds, lambda seed: _battle_values(
                              team, loadouts, override, label, profile, (seed,))[0],
                          balance_scope=(team, equipped_runes))
    return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), sum(values), len(values)


def _candidate_row(name, build, rank, stat_rank, layout_entry, tiers):
    stat_label, layout = layout_entry
    wins = sum(v[0] for v in tiers.values())
    count = sum(v[1] for v in tiers.values())
    bonuses = dict.fromkeys(STAT_NAMES, 0)
    for triple in layout:
        for stat, value in Rune("stat_only", triple).bonuses().items():
            bonuses[stat] += value
    return {"sets": build, "rank_by_tags": rank + 1, "stat_label": stat_label,
            "stat_rank": stat_rank + 1, "stat_layout": layout, "stat_bonuses": bonuses,
            **_metrics(wins, count),
            "tier_results": {tier: {"wins": v[0], "battles": v[1]} for tier, v in tiers.items()},
            "wins": wins, "battles": count}


def _row_rank(row):
    # Compare exact win fractions before using deterministic tag/stat tie breakers.
    return (-row["wins"] / row["battles"], row["rank_by_tags"], row["stat_rank"])


def _metrics(wins, count):
    rate = round(100 * wins / count, 2) if count else 0.0
    return {"wins": wins, "battles": count, "win_rate": rate, "overall_rating": rate}


def representative_winner(selections):
    """Summarize the most frequent winning build in its winning contexts."""
    builds = defaultdict(list)
    for rows in selections.values():
        winner = rows[0]
        builds[tuple(winner["sets"])].append(winner)
    def selection_rate(row):
        return row.get("selection_metrics", row)["win_rate"]

    sets, rows = min(builds.items(), key=lambda item: (
        -len(item[1]), -sum(selection_rate(r) for r in item[1]) / len(item[1]), item[0]))
    return {"sets": sets, "winning_team_count": len(rows),
            "win_rate": round(sum(r["win_rate"] for r in rows) / len(rows), 2)}


def summarize_runes(details):
    """Pool each build's best tested stat allocation per formation."""
    configurations = {}
    for wearer, teams in details.items():
        for team, rows in teams.items():
            seen = set()
            for row in rows:
                sets = tuple(row["sets"])
                if sets in seen:
                    continue
                seen.add(sets)
                key = wearer + "." + "+".join(dict.fromkeys(sets))
                build = configurations.setdefault(key, {
                    "wearer": wearer, "sets": sets, "tiers": {}, "by_team": {}})
                build["by_team"][team] = {
                    "stat_bonuses": row["stat_bonuses"], "rating": row["overall_rating"]}
                for tier, values in row["tier_results"].items():
                    total = build["tiers"].setdefault(tier, {"wins": 0, "battles": 0})
                    for field in total:
                        total[field] += values[field]
    return rune_configurations_by_win_rate(configurations)


def rune_configurations_by_win_rate(configurations):
    """Publish overall win rates, including every encounter tier."""
    normalized = {}
    for key, original in configurations.items():
        build = dict(original)
        tiers = build.pop("tiers", None)
        build.pop("elite_boss_win_percent", None)
        build.setdefault("team_count", len(build.get("by_team", {})))
        if tiers is not None:
            wins = sum(t["wins"] for t in tiers.values())
            battles = sum(t["battles"] for t in tiers.values())
            build.update(wins=wins, battles=battles,
                         win_rate=round(100 * wins / battles, 2) if battles else 0.0)
        normalized[key] = build
    return rank_ratings(normalized)


def rune_rating_table(configurations):
    """Compact, descending Rune ratings for the public report."""
    return {key: {"rank": rank, "wearer": row["wearer"], "sets": row["sets"],
                  "win_rate": row["win_rate"], "wins": row["wins"],
                  "battles": row["battles"], "team_count": row["team_count"]}
            for rank, (key, row) in enumerate(
                rune_configurations_by_win_rate(configurations).items(), 1)}


REBORN_TEST_SEEDS = FULL_TEST_SEEDS


def run_shortlist(seeds=REBORN_TEST_SEEDS, workers=None, cache_path=None, stat_count=3, max_formations=7,
                  *, full_sets_only=False, batch_size=64, engine="python", build_limit=7):
    seeds = tuple(seeds)
    workers = default_workers() if workers is None else workers
    if len(seeds) < 2 or len(set(seeds)) != len(seeds) or workers < 1 or batch_size < 1:
        raise ValueError("Provide at least two distinct seeds and a positive worker count")
    if engine not in ("python", "rust"):
        raise ValueError("Choose a supported engine")
    split = len(seeds) // 2
    selection_seeds, scoring_seeds = seeds[:split], seeds[split:]
    if build_limit < 1:
        raise ValueError("Build limit must be positive")
    if not 1 <= stat_count <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    validate_allocation_rules()
    context_cache = prepare_cache(cache_path) if cache_path and engine == "python" else None
    cache = context_cache
    if cache_path and engine == "rust":
        from reborn.parity.battle_cache import RustBattleCache
        cache = RustBattleCache.create(cache_path)
    contexts = cached_formation_contexts(max_formations, context_cache)
    teams = sorted({team for group in contexts.values() for team in group})
    baseline = {team: recommend_team(team, include_mixed=not full_sets_only) for team in teams}
    shared_builds = {n: shared_ranked_sets(n, group, limit=build_limit, include_mixed=not full_sets_only)
                     for n, group in contexts.items() if group}
    candidates = {(n, team): shared_builds[n]
                  for n, group in contexts.items() for team in group}
    layouts = {(n, team, build): stat_shortlist(n, stat_count, sets=build, team=team)
               for (n, team), builds in candidates.items() for build in builds}
    # Reuse identical complete team loadouts across wearers and candidates.
    variants = {}
    candidate_keys = {}
    for (name, team), builds in candidates.items():
        for build in builds:
            for stat_rank, (_, layout) in enumerate(layouts[name, team, build]):
                loadouts = dict(baseline[team], **{name: build})
                override = (name, layout)
                key = (team, tuple((n, loadouts[n]) for n in team), override)
                variants[key] = (loadouts, override)
                candidate_keys[name, team, build, stat_rank] = key
    def phase_jobs(keys, phase_seeds):
        return [(key[0], variants[key][0], variants[key][1], label, profile, phase_seeds, cache)
                for key in keys for label in PHASE1_LINEUPS for profile in TEST_PROFILES]

    execution_metrics = []

    def run_phase(pool, jobs):
        from benchmark_batches import execute_phase

        totals = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        measurements = {}
        results = execute_phase(pool, jobs, cache, batch_size=batch_size, engine=engine,
                                metrics=measurements)
        execution_metrics.append(measurements)
        for team, loadouts, override, tier, wins, count in results:
            key = (team, tuple((n, loadouts[n]) for n in team), override)
            row = totals[key][tier]
            row[0] += wins
            row[1] += count
        return totals

    with (ProcessPoolExecutor(workers) if workers > 1 else nullcontext()) as pool:
        selection_jobs = phase_jobs(variants, selection_seeds)
        selection_totals = run_phase(pool, selection_jobs)
        selection_rows = {}
        scoring_keys = set()
        for (name, team), builds in candidates.items():
            for rank, build in enumerate(builds):
                options = []
                for stat_rank, layout_entry in enumerate(layouts[name, team, build]):
                    key = candidate_keys[name, team, build, stat_rank]
                    row = _candidate_row(name, build, rank, stat_rank, layout_entry,
                                         selection_totals[key])
                    selection_rows[name, team, build, stat_rank] = row
                    options.append((row, key))
                # Keep the best stat allocation for each build.
                scoring_keys.add(min(options, key=lambda pair: _row_rank(pair[0]))[1])
        # Score each selected stat allocation on independent seeds.
        scoring_jobs = phase_jobs((key for key in variants if key in scoring_keys), scoring_seeds)
        scoring_totals = run_phase(pool, scoring_jobs)
    details, ratings = {}, {}
    for name, group in contexts.items():
        total = [0, 0]
        selections = {}
        for team in group:
            ranked = []
            for rank, build in enumerate(candidates[name, team]):
                for stat_rank, layout_entry in enumerate(layouts[name, team, build]):
                    key = candidate_keys[name, team, build, stat_rank]
                    selection = selection_rows[name, team, build, stat_rank]
                    if key in scoring_totals:
                        scoring = _candidate_row(name, build, rank, stat_rank, layout_entry,
                                                 scoring_totals[key])
                        scoring["scoring_evaluated"] = True
                    else:
                        scoring = dict(selection)
                        for field in ("win_rate", "overall_rating", "tier_results", "wins", "battles"):
                            scoring[field] = None
                        scoring["scoring_evaluated"] = False
                    scoring["selection_metrics"] = selection
                    ranked.append((selection, scoring))
            ranked.sort(key=lambda pair: _row_rank(pair[0]))
            rows = [scoring for _, scoring in ranked]
            selections[",".join(team)] = rows
            winner = rows[0]
            total[0] += winner["wins"]
            total[1] += winner["battles"]
        ratings[name] = {**_metrics(*total), "formation_count": len(group),
                         "representative_winner": representative_winner(selections),
                         "winning_builds_by_team": {
                             team: rows[0]["sets"] for team, rows in selections.items()},
                         "winning_stats_by_team": {
                             team: rows[0]["stat_bonuses"] for team, rows in selections.items()}}
        details[name] = selections
    configurations = summarize_runes(details)
    rune_results = {"seeds": scoring_seeds, "ratings": rune_rating_table(configurations),
                    "formations": contexts, "configurations": configurations,
                    "shared_shortlist": True,
                    "method": "Overall wins across all encounters score each build's stat allocation "
                              "selected on selection seeds and scored on independent seeds. "
                              "Every shortlisted build covers the same formations for its wearer."}
    if full_sets_only:
        ratings = with_best_full_runes(ratings, rune_results["ratings"])
    ratings = ranked_character_ratings(ratings)
    # Selection remains based on selection seeds. Present scored candidates by
    # their final win rate and retain the selection rank for auditability.
    for teams in details.values():
        for team, rows in teams.items():
            for selection_rank, row in enumerate(rows, 1):
                row.pop("tier_results", None)
                row["selection_metrics"].pop("tier_results", None)
                row["selection_rank"] = selection_rank
                row["selected_for_formation"] = selection_rank == 1
            teams[team] = sorted(rows, key=lambda row: (
                row["win_rate"] is None, -(row["win_rate"] or 0),
                row["selection_rank"]))
    return {"engine": engine, "configuration_budget": {"full_builds": build_limit,
            "mixed_builds": 0 if full_sets_only else build_limit, "stat_allocations": stat_count,
            "formation_budget": max_formations}, "execution_metrics": dict(zip(("selection", "scoring"), execution_metrics)),
            "test_type": "character_performance" if full_sets_only else "unified_balance",
            "seeds": seeds, "selection_seeds": selection_seeds, "scoring_seeds": scoring_seeds,
            "formations": contexts,
            "stat_shortlists": {n: stat_shortlist(n, stat_count) for n in contexts},
            "stat_shortlists_by_build": {
                n: {",".join(team): {"|".join(build): layouts[n, team, build]
                                      for build in candidates[n, team]}
                    for team in group}
                for n, group in contexts.items()},
            "unique_team_loadouts": len(variants),
            "scored_battles": sum(len(job[5]) for job in selection_jobs + scoring_jobs),
            "candidate_battles": {"selection": sum(len(job[5]) for job in selection_jobs),
                                  "scoring": sum(len(job[5]) for job in scoring_jobs)},
            "character_ratings": ratings, "rune_results": rune_results, "candidate_results": details,
            "method": "A shared pool maximizes total synergy with evenly capped appearances. "
                      "Every selected appearance counts toward its character rating. "
                      + ("Up to five full Rune builds are synergy-ranked per character across all teams. "
                         if full_sets_only else
                         f"Up to {build_limit} full and {build_limit} mixed builds are synergy-ranked per character across all teams. ")
                      + "Builds and stats are selected "
                      "on selection seeds. Each build's selected stats are scored on disjoint seeds."}


if __name__ == "__main__":
    from phase1_balance_benchmark import main
    main()

