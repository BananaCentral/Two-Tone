"""Compare small Reborn rating budgets against the validated 1,000-seed report."""
import argparse
import gzip
import json
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rune_shortlist_benchmark import run_shortlist

DEFAULT_BUDGETS = [2, 6, 10, 12, 16, 20, 24, 28, 32, 36, 40, 80, 160]


def identity(row):
    return tuple(row["sets"]), tuple(sorted(row["stat_bonuses"].items()))


def selected(rows):
    return next(row for row in rows if row["selection_rank"] == 1)


def top_three(rows):
    return set(sorted(rows, key=lambda k: (-rows[k]["win_rate"], k))[:3])


def compare(report, reference):
    a, b = report["character_ratings"], reference["character_ratings"]
    ra, rb = report["rune_results"]["ratings"], reference["rune_results"]["ratings"]
    errors = [abs(a[k]["win_rate"] - b[k]["win_rate"]) for k in a]
    regrets, exact = [], []
    for name, teams in report["candidate_results"].items():
        for team, rows in teams.items():
            ref_rows = reference["candidate_results"][name][team]
            chosen, best = selected(rows), selected(ref_rows)
            match = next(row for row in ref_rows if identity(row) == identity(chosen))
            regrets.append(best["selection_metrics"]["win_rate"] -
                           match["selection_metrics"]["win_rate"])
            exact.append(identity(chosen) == identity(best))
    return {
        "char_mae": mean(errors),
        "char_max": max(errors),
        "top3": len(top_three(a) & top_three(b)),
        "rune_mae": mean(abs(ra[k]["win_rate"] - rb[k]["win_rate"]) for k in ra.keys() & rb.keys()),
        "exact_match": 100 * mean(exact),
        "regret": mean(regrets),
        "regret_p90": sorted(regrets)[int(.9 * (len(regrets) - 1))],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budgets", type=int, nargs="+", default=DEFAULT_BUDGETS)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 50 or any(n < 2 or n > 999 or n % 2 for n in args.budgets):
        parser.error("Use 1–50 repeats and even budgets between 2 and 998")
    with gzip.open(ROOT / "Reports/reborn-phase1-validated-1000.json.gz") as f:
        reference = json.load(f)
    results = []
    for rep in range(args.repeats):
        for n in args.budgets:
            base = 10000 + rep * 10000
            seeds = tuple(range(base, base + n // 2)) + tuple(range(base + 5000, base + 5000 + n // 2))
            start = perf_counter()
            report = run_shortlist(seeds=seeds, workers=args.workers, engine="rust", batch_size=1024, max_formations=5, build_limit=5)
            row = dict(n=n, rep=rep, **compare(report, reference), seconds=round(perf_counter() - start, 2))
            results.append(row)
            args.output.write_text(json.dumps(results, indent=2))
            print(row, flush=True)


if __name__ == "__main__":
    main()
