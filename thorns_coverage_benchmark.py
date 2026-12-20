"""Add a four-piece Thorns win-rate check to a saved full benchmark."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from battle_executor import default_workers
from phase1_balance_benchmark import formation_contexts
from rating_report import PHASE1_LINEUPS
from rating_runner import TEST_PROFILES
from rune_shortlist_benchmark import _battle_batch
from rune_synergy import recommend_team, stat_shortlist


def main(report_path):
    path = Path(report_path)
    report = json.loads(path.read_text())
    selection = tuple(report["selection_seeds"])
    scoring = tuple(report["scoring_seeds"])
    contexts = formation_contexts()
    jobs = []
    for name, teams in contexts.items():
        for team in teams:
            loadouts = dict(recommend_team(team), **{name: ("thorns",) * 4})
            for rank, (_, layout) in enumerate(stat_shortlist(name, sets=("thorns",) * 4, team=team)):
                override = (name, layout)
                for label in PHASE1_LINEUPS:
                    for profile in TEST_PROFILES:
                        jobs.append((name, team, rank, (team, loadouts, override, label,
                                                       profile, selection, None)))
    from collections import defaultdict
    totals = defaultdict(lambda: [0, 0])
    def collect(rows, metadata):
        for (name, team, rank, _), (_, _, _, _, wins, count) in zip(metadata, rows):
            totals[name, team, rank][0] += wins
            totals[name, team, rank][1] += count
    with ProcessPoolExecutor(default_workers()) as pool:
        collect(pool.map(_battle_batch, (j[-1] for j in jobs)), jobs)
        best = {}
        for name, teams in contexts.items():
            for team in teams:
                ranks = range(len(stat_shortlist(name, sets=("thorns",) * 4, team=team)))
                best[name, team] = min(ranks, key=lambda r: (
                    -totals[name, team, r][0] / totals[name, team, r][1], r))
        scored = [j for j in jobs if j[2] == best[j[0], j[1]]]
        scored_jobs = [(*j[-1][:5], scoring, None) for j in scored]
        for key in list(totals):
            totals[key] = [0, 0]
        collect(pool.map(_battle_batch, scored_jobs), scored)
    results = {}
    for name, teams in contexts.items():
        rows = {",".join(team): {"stat_rank": best[name, team] + 1,
                "wins": totals[name, team, best[name, team]][0],
                "battles": totals[name, team, best[name, team]][1]} for team in teams}
        wins = sum(r["wins"] for r in rows.values())
        count = sum(r["battles"] for r in rows.values())
        results[name] = {"win_rate": round(100 * wins / count, 2), "by_team": rows}
    report["thorns_four_piece_validation"] = {"selection_seeds": selection,
        "scoring_seeds": scoring, "results": results}
    path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report")
    main(parser.parse_args().report)
