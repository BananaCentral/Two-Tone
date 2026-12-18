"""Test separate full and mixed Rune shortlists on shared seeds."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from functools import lru_cache

from balance_cache import cached_batch, prepare_cache
from battle_executor import default_workers
from phase1_balance_benchmark import FULL_TEST_SEEDS, formation_contexts
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from rune_synergy import ranked_sets, recommend_team, stat_shortlist, synergy_runes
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
            runes = synergy_runes(n, loadouts[n], rotation)
        allies.append(equip_runes(CHARACTER_FACTORIES[n](), runes).unit)
    return tuple(allies)


def _battle_batch(job):
    team, loadouts, override, label, profile, seeds, cache = job
    loadout_key = tuple((n, tuple(loadouts[n])) for n in team)

    def battle(seed):
        allies = _equipped_team(team, loadout_key, override, seed % 5)
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile, seed=seed,
                                     outcome_only=True)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete shortlist battle")
        return result["outcome"] == "ally_victory"

    values = cached_batch(cache, ["win_only_v1", team, loadouts, override, label, profile],
                          seeds, battle)
    return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), sum(values), len(values)


@lru_cache(maxsize=8192)
def _joint_team(team, loadout_key, overrides, rotation):
    loadouts, layouts = dict(loadout_key), dict(overrides)
    return tuple(equip_runes(
        CHARACTER_FACTORIES[n](),
        [Rune(s, triple) for s, triple in zip(loadouts[n], layouts[n])]
        if n in layouts else synergy_runes(n, loadouts[n], rotation)).unit for n in team)


def _joint_batch(job):
    team, loadout_key, overrides, label, profile, seeds, cache = job

    def battle(seed):
        allies = _joint_team(team, loadout_key, overrides, seed % 5)
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile,
                                     seed=seed, outcome_only=True)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete joint battle")
        return result["outcome"] == "ally_victory"

    values = cached_batch(cache, ["win_joint_v1", team, loadout_key, overrides, label, profile],
                          seeds, battle)
    return team, sum(values), len(values)


def _candidate_row(name, build, rank, stat_rank, layout_entry, tiers):
    stat_label, layout = layout_entry
    wins = sum(v[0] for v in tiers.values())
    count = sum(v[1] for v in tiers.values())
    bonuses = dict.fromkeys(STAT_NAMES, 0)
    for triple in layout:
        for stat, value in Rune("stat_only", triple).bonuses().items():
            bonuses[stat] += value
    elite_boss = sum(100 * tiers[t][0] / tiers[t][1] for t in ("elite", "boss")) / 2
    return {"sets": build, "rank_by_tags": rank + 1, "stat_label": stat_label,
            "stat_rank": stat_rank + 1, "stat_layout": layout, "stat_bonuses": bonuses,
            **_metrics(wins, count), "elite_boss_win_rate": round(elite_boss, 2),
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
    def selection_elite(row):
        return row.get("selection_metrics", row)["elite_boss_win_rate"]

    sets, rows = min(builds.items(), key=lambda item: (
        -len(item[1]), -sum(selection_elite(r) for r in item[1]) / len(item[1]), item[0]))
    return {"sets": sets, "winning_team_count": len(rows),
            "elite_boss_win_rate": round(sum(r["elite_boss_win_rate"] for r in rows) / len(rows), 2)}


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
    for build in configurations.values():
        for tier in build["tiers"].values():
            tier["win_rate_percent"] = round(100 * tier["wins"] / tier["battles"], 2)
        build["elite_boss_win_percent"] = round(sum(
            build["tiers"][tier]["win_rate_percent"] for tier in ("elite", "boss")) / 2, 2)
        build["team_count"] = len(build["by_team"])
    return configurations


def run_shortlist(seeds=FULL_TEST_SEEDS, workers=None, cache_path=None, stat_count=3, max_formations=5):
    seeds = tuple(seeds)
    workers = default_workers() if workers is None else workers
    if len(seeds) < 2 or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide at least two distinct seeds and a positive worker count")
    split = len(seeds) // 2
    selection_seeds, scoring_seeds = seeds[:split], seeds[split:]
    if not 1 <= stat_count <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    cache = prepare_cache(cache_path) if cache_path else None
    contexts = formation_contexts(max_formations)
    teams = sorted({team for group in contexts.values() for team in group})
    baseline = {team: recommend_team(team) for team in teams}
    candidates = {(n, team): ranked_sets(n, team, limit=5, separate=True)
                  for n, group in contexts.items() for team in group}
    layouts = {n: stat_shortlist(n, stat_count) for n in contexts}
    # Reuse identical complete team loadouts across wearers and candidates.
    variants = {}
    candidate_keys = {}
    for (name, team), builds in candidates.items():
        for build in builds:
            for stat_rank, (_, layout) in enumerate(layouts[name]):
                loadouts = dict(baseline[team], **{name: build})
                override = (name, layout) if stat_rank else None
                key = (team, tuple((n, loadouts[n]) for n in team), override)
                variants[key] = (loadouts, override)
                candidate_keys[name, team, build, stat_rank] = key
    def phase_jobs(keys, phase_seeds):
        return [(key[0], variants[key][0], variants[key][1], label, profile, phase_seeds, cache)
                for key in keys for label in PHASE1_LINEUPS for profile in TEST_PROFILES]

    def run_phase(pool, jobs):
        totals = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        results = (pool.map(_battle_batch, jobs, chunksize=1) if pool is not None
                   else map(_battle_batch, jobs))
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
                for stat_rank, layout_entry in enumerate(layouts[name]):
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
    joint_members = defaultdict(dict)
    for name, group in contexts.items():
        total = [0, 0]
        selections = {}
        for team in group:
            ranked = []
            for rank, build in enumerate(candidates[name, team]):
                for stat_rank, layout_entry in enumerate(layouts[name]):
                    key = candidate_keys[name, team, build, stat_rank]
                    selection = selection_rows[name, team, build, stat_rank]
                    if key in scoring_totals:
                        scoring = _candidate_row(name, build, rank, stat_rank, layout_entry,
                                                 scoring_totals[key])
                        scoring["scoring_evaluated"] = True
                    else:
                        scoring = dict(selection)
                        for field in ("win_rate", "overall_rating", "elite_boss_win_rate",
                                      "tier_results", "wins", "battles"):
                            scoring[field] = None
                        scoring["scoring_evaluated"] = False
                    scoring["selection_metrics"] = selection
                    ranked.append((selection, scoring))
            ranked.sort(key=lambda pair: _row_rank(pair[0]))
            rows = [scoring for _, scoring in ranked]
            selections[",".join(team)] = rows
            winner = rows[0]
            joint_members[team][name] = (winner["sets"], winner["stat_rank"] - 1)
            total[0] += winner["wins"]
            total[1] += winner["battles"]
        ratings[name] = {**_metrics(*total), "formation_count": len(group),
                         "representative_winner": representative_winner(selections),
                         "winning_builds_by_team": {
                             team: rows[0]["sets"] for team, rows in selections.items()},
                         "winning_stats_by_team": {
                             team: rows[0]["stat_bonuses"] for team, rows in selections.items()}}
        details[name] = selections
    rune_results = {"seeds": scoring_seeds, "formations": contexts,
                    "configurations": summarize_runes(details),
                    "method": "Elite/Boss wins score each build's stat allocation selected on "
                              "selection seeds and scored on independent seeds. "
                              "Builds can have different formation coverage."}
    joint_seeds = scoring_seeds
    joint_jobs = []
    for team, members in sorted(joint_members.items()):
        loadouts = recommend_team(team)
        overrides = []
        for name, (build, stat_rank) in members.items():
            loadouts[name] = build
            if stat_rank:
                overrides.append((name, layouts[name][stat_rank][1]))
        key = tuple((name, loadouts[name]) for name in team)
        for label in PHASE1_LINEUPS:
            for profile in TEST_PROFILES:
                joint_jobs.append((team, key, tuple(sorted(overrides)), label, profile,
                                   joint_seeds, cache))
    joint = defaultdict(lambda: [0, 0])
    with (ProcessPoolExecutor(workers) if workers > 1 else nullcontext()) as pool:
        results = (pool.map(_joint_batch, joint_jobs, chunksize=1) if pool is not None
                   else map(_joint_batch, joint_jobs))
        for team, wins, count in results:
            joint[team][0] += wins
            joint[team][1] += count
    joint_validation = {
        ",".join(team): {**_metrics(wins, count), "win_rate_percent": round(100 * wins / count, 2),
                         "optimized_members": sorted(joint_members[team])}
        for team, (wins, count) in joint.items()}
    joint_totals = defaultdict(lambda: [0, 0])
    for team, (wins, count) in joint.items():
        for name in joint_members[team]:
            joint_totals[name][0] += wins
            joint_totals[name][1] += count
    joint_ratings = {name: _metrics(*total) for name, total in joint_totals.items()}
    return {"seeds": seeds, "selection_seeds": selection_seeds, "scoring_seeds": scoring_seeds,
            "formations": contexts,
            "stat_shortlists": layouts,
            "unique_team_loadouts": len(variants),
            "scored_battles": sum(len(job[5]) for job in selection_jobs + scoring_jobs),
            "candidate_battles": {"selection": sum(len(job[5]) for job in selection_jobs),
                                  "scoring": sum(len(job[5]) for job in scoring_jobs)},
            "joint_validation": {"seeds": joint_seeds,
                                 "battles": sum(len(job[5]) for job in joint_jobs),
                                 "teams": joint_validation, "character_ratings": joint_ratings},
            "character_ratings": ratings, "rune_results": rune_results, "candidate_results": details,
            "method": "Connected teams are balanced by character exposure. Up to five full "
                      "and five mixed builds are ranked separately. Builds and stats are selected "
                      "on selection seeds. Each build's selected stats are scored on disjoint seeds. Joint testing uses "
                      "scoring seeds for members with a tested context. "
                      "Other members keep recommended builds."}


if __name__ == "__main__":
    from phase1_balance_benchmark import main
    main()
