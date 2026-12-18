"""Test up to five Rune builds and three stat allocations per wearer."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from pathlib import Path

from balance_cache import cached_batch, prepare_cache
from phase1_balance_benchmark import _reference_batch, formation_contexts
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS, score_rating
from rating_runner import DEFAULT_SEEDS, TEST_PROFILES, run_weighted_battle
from rune_benchmark import encounter_tier
from rune_synergy import ranked_sets, recommend_team, stat_shortlist, synergy_runes
from runes import Rune, STAT_NAMES, equip_runes
from two_tone import round_value


def _battle_batch(job):
    team, loadouts, override, label, profile, seeds, cache = job

    # Keep the full HPI payload for each seed in the cache.
    def battle(seed):
        allies = []
        for n in team:
            if override and n == override[0]:
                runes = [Rune(s, main, subs) for s, (main, subs) in zip(loadouts[n], override[1])]
            else:
                runes = synergy_runes(n, loadouts[n], seed)
            allies.append(equip_runes(CHARACTER_FACTORIES[n](), runes).unit)
        result = run_weighted_battle(allies, PHASE1_LINEUPS[label], profile, seed=seed)
        if result["outcome"] not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete shortlist battle")
        return result["outcome"] == "ally_victory", result["hpi_attribution"]["hpi_by_actor"]

    identity = (["all", "shortlist_stats_v1", team, loadouts, override, label, profile] if override
                else ["all", "shortlist_v1", team, loadouts, label, profile])
    values = cached_batch(cache, identity, seeds, battle)
    return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), values


def _metrics(wins, count, hpi, quota):
    mean_hpi = round_value(Fraction(hpi, count))
    win = round_value(Fraction(100 * wins, count))
    return {"actual_hpi": mean_hpi, "quota": quota, **score_rating(mean_hpi, quota, win)}


def representative_winner(selections):
    """Summarize the most frequent winning build in its winning contexts."""
    builds = defaultdict(list)
    for rows in selections.values():
        winner = rows[0]
        builds[tuple(winner["sets"])].append(winner)
    sets, rows = min(builds.items(), key=lambda item: (
        -len(item[1]), -sum(r["elite_boss_win_rate"] for r in item[1]) / len(item[1]), item[0]))
    return {"sets": sets, "winning_team_count": len(rows),
            "elite_boss_win_rate": round(sum(r["elite_boss_win_rate"] for r in rows) / len(rows), 2)}


def run_shortlist(seeds=DEFAULT_SEEDS, workers=8, cache_path=None, stat_count=3):
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Provide distinct seeds and a positive worker count")
    if not 1 <= stat_count <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    cache = prepare_cache(cache_path) if cache_path else None
    contexts = formation_contexts()
    teams = sorted({team for group in contexts.values() for team in group})
    baseline = {team: recommend_team(team) for team in teams}
    candidates = {(n, team): ranked_sets(n, team) for n, group in contexts.items() for team in group}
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
    jobs = [(team, loadouts, override, label, profile, seeds, cache)
            for (team, _, _), (loadouts, override) in variants.items()
            for label in PHASE1_LINEUPS for profile in TEST_PROFILES]
    aggregates = defaultdict(lambda: defaultdict(lambda: [0, 0, defaultdict(int)]))
    with ProcessPoolExecutor(workers) as pool:
        refs = list(pool.map(_reference_batch, [
            (label, profile, seeds) for label in PHASE1_LINEUPS for profile in TEST_PROFILES]))
        sums = defaultdict(int)
        for label, value in refs:
            sums[label] += value
        quotas = [round_value(Fraction(v, 4 * len(seeds) * len(TEST_PROFILES))) for v in sums.values()]
        quota = round_value(Fraction(sum(quotas), len(quotas)))
        for team, loadouts, override, tier, values in pool.map(_battle_batch, jobs):
            key = (team, tuple((n, loadouts[n]) for n in team), override)
            row = aggregates[key][tier]
            for win, hpi in values:
                row[0] += win
                row[1] += 1
                for name, value in hpi.items():
                    row[2][name] += value
    details = {}
    ratings = {}
    for name, group in contexts.items():
        total = [0, 0, 0]
        selections = {}
        for team in group:
            rows = []
            for rank, build in enumerate(candidates[name, team]):
                for stat_rank, (stat_label, layout) in enumerate(layouts[name]):
                    tiers = aggregates[candidate_keys[name, team, build, stat_rank]]
                    wins = sum(v[0] for v in tiers.values())
                    count = sum(v[1] for v in tiers.values())
                    hpi = sum(v[2][name] for v in tiers.values())
                    metrics = _metrics(wins, count, hpi, quota)
                    elite_boss = sum(100 * tiers[t][0] / tiers[t][1] for t in ("elite", "boss")) / 2
                    bonuses = dict.fromkeys(STAT_NAMES, 0)
                    for main, subs in layout:
                        for stat, value in Rune("stat_only", main, subs).bonuses().items():
                            bonuses[stat] += value
                    rows.append({"sets": build, "rank_by_tags": rank + 1,
                                 "stat_label": stat_label, "stat_rank": stat_rank + 1,
                                 "stat_layout": layout, "stat_bonuses": bonuses, **metrics,
                                 "elite_boss_win_rate": round(elite_boss, 2),
                                 "wins": wins, "battles": count, "hpi_sum": hpi})
            # Prefer higher measured rating, then HPI, then win rate, then tag rank.
            rows.sort(key=lambda r: (-r["overall_rating"], -r["actual_hpi"],
                                     -r["win_rate"], r["rank_by_tags"], r["stat_rank"]))
            winner = rows[0]
            total[0] += winner["wins"]
            total[1] += winner["battles"]
            total[2] += winner["hpi_sum"]
            selections[",".join(team)] = rows
        ratings[name] = {**_metrics(*total, quota), "formation_count": len(group),
                         "representative_winner": representative_winner(selections),
                         "winning_builds_by_team": {
                             team: rows[0]["sets"] for team, rows in selections.items()},
                         "winning_stats_by_team": {
                             team: rows[0]["stat_bonuses"] for team, rows in selections.items()}}
        details[name] = selections
    return {"seeds": seeds, "reference_quota": quota, "formations": contexts,
            "stat_shortlists": layouts,
            "unique_team_loadouts": len(variants), "scored_battles": len(jobs) * len(seeds),
            "character_ratings": ratings, "candidate_results": details,
            "method": "Each Rune and stat combination replaces one wearer on a synergy-equipped baseline team. "
                      "Winners are selected per formation by rating on the same seeds used for reporting. "
                      "Winning loadouts are not jointly resimulated. Scores may be optimistic."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--stat-count", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--cache-path", type=Path)
    parser.add_argument("--output", type=Path,
                        default=Path("Reports/phase1-rune-stat-shortlist.json"))
    args = parser.parse_args()
    report = run_shortlist(range(args.seed_count), args.workers, args.cache_path, args.stat_count)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["character_ratings"], indent=2))
