"""Run the full Phase 1 shortlist with Rust combat and existing synergy selection."""
import argparse
import gzip
import json
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from battle_executor import default_workers
from rune_shortlist_benchmark import run_shortlist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--engine", choices=("rust", "python"), default="rust")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or ROOT / f"Reports/{'reborn' if args.engine == 'rust' else 'python'}-phase1-cold.json.gz"
    start = perf_counter()
    print(f"Starting 10-seed cold {args.engine} rating run with {args.workers} workers", flush=True)
    report = run_shortlist(workers=args.workers, engine=args.engine)
    report["elapsed_seconds"] = round(perf_counter() - start, 3)
    report["workers"] = args.workers
    report["cache"] = "disabled"
    output.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(report, indent=2) + "\n"
    if output.suffix == ".gz":
        output.write_bytes(gzip.compress(content.encode(), mtime=0))
    else:
        output.write_text(content)
    print(f"Completed in {report['elapsed_seconds']} s. Report: {output}", flush=True)


if __name__ == "__main__":
    main()
