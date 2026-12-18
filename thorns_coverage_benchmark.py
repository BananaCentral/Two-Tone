from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import json
from phase1_balance_benchmark import formation_contexts
from rating_report import PHASE1_LINEUPS
from rating_runner import TEST_PROFILES, DEFAULT_SEEDS
from rune_shortlist_benchmark import _battle_batch, _metrics
from rune_synergy import recommend_team, stat_shortlist
from two_tone import round_value

def main(report_path):
    contexts = formation_contexts(5)
    seeds = tuple(DEFAULT_SEEDS)
    with open(report_path) as f:
        report = json.load(f)
    quota = report['reference_quota']
    jobs = []
    for name, teams in contexts.items():
        for team in teams:
            baseline = recommend_team(team)
            loadouts = dict(baseline, **{name: ('thorns',)*4})
            for rank, (label, layout) in enumerate(stat_shortlist(name)):
                override = (name, layout) if rank else None
                for encounter in PHASE1_LINEUPS:
                    for profile in TEST_PROFILES:
                        jobs.append((name, team, rank, label,
                                     (team, loadouts, override, encounter, profile, seeds, None)))
    aggregates = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    def consume(results):
        for (name, team, rank, label, _), (_, _, _, tier, wins, count, hpi) in results:
            row = aggregates[name, team, rank, label][tier]
            row[0] += wins
            row[1] += count
            row[2] += hpi[name]
    with ProcessPoolExecutor(8) as pool:
        consume(zip(jobs, pool.map(_battle_batch, (j[-1] for j in jobs), chunksize=4)))
    choices = defaultdict(lambda: defaultdict(list))
    for (name, team, rank, label), tiers in aggregates.items():
        wins = sum(v[0] for v in tiers.values())
        count = sum(v[1] for v in tiers.values())
        hpi = sum(v[2] for v in tiers.values())
        row = dict(stat_label=label, stat_rank=rank+1, **_metrics(wins,count,hpi,quota),
                   elite_boss_win_rate=round(sum(100*tiers[t][0]/tiers[t][1]
                                                 for t in ('elite','boss'))/2,2),
                   tier_results={t:dict(wins=v[0],battles=v[1],wearer_hpi=v[2]) for t,v in tiers.items()},
                   wins=wins,battles=count,hpi_sum=hpi)
        choices[name][team].append(row)
    results = {}
    for name, teams in choices.items():
        bests = {}
        totals = [0,0,0]
        for team, rows in teams.items():
            best = min(rows, key=lambda r:(-r['overall_rating'],-r['actual_hpi'],-r['win_rate'],r['stat_rank']))
            bests[','.join(team)] = best
            for i,key in enumerate(('wins','battles','hpi_sum')):
                totals[i] += best[key]
        elite_boss = sum(row['elite_boss_win_rate'] for row in bests.values())/len(bests)
        results[name] = dict(**_metrics(*totals,quota), elite_boss_win_rate=round(elite_boss,2),
                             by_team=bests)
    report['thorns_four_piece_validation'] = {
        'method': 'Four-piece Thorns on each wearer across the same formations, seeds, profiles and encounters. Other allies retain recommended builds. Best of three stat layouts selected on the same seeds.',
        'additional_battles': len(jobs)*len(seeds), 'results':results}
    with open(report_path,'w') as f:
        json.dump(report,f,indent=2)
        f.write('\n')
if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description="Add four-piece Thorns validation to a full report.")
    parser.add_argument("report", help="Path to the completed full benchmark JSON")
    main(parser.parse_args().report)
