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
    parser.add_argument("--seeds", type=int, default=100, help="Total seeds split between selection and scoring")
    parser.add_argument("--build-limit", type=int, default=7, help="Maximum full and mixed builds each")
    parser.add_argument("--max-formations", type=int, default=7, help="Formation budget per character")
    parser.add_argument("--batch-size", type=int, help="Maximum battles per worker task")
    parser.add_argument("--engine", choices=("rust", "python"), default="rust")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cache-path", type=Path, help="Enable persistent battle caching at this SQLite path")
    args = parser.parse_args()
    if (args.seeds < 2 or args.build_limit < 1 or not 1 <= args.max_formations <= 7
            or (args.batch_size is not None and args.batch_size < 1)):
        parser.error("Use at least two seeds, a positive build limit and batch size, and 1–7 formations")
    batch_size = args.batch_size or (1024 if args.seeds >= 50 else 256)
    suffix = f"-{args.build_limit}x{args.build_limit}-f{args.max_formations}-{args.seeds}-seeds"
    output = args.output or ROOT / f"Reports/{'reborn' if args.engine == 'rust' else 'python'}-phase1-cold{suffix}.json.gz"
    start = perf_counter()
    mode = "cached" if args.cache_path else "uncached"
    print(f"Starting {args.seeds}-seed {mode} {args.engine} rating run with {args.workers} workers", flush=True)
    report = run_shortlist(seeds=range(args.seeds), workers=args.workers, engine=args.engine,
                           batch_size=batch_size, cache_path=args.cache_path,
                           build_limit=args.build_limit, max_formations=args.max_formations)
    report["elapsed_seconds"] = round(perf_counter() - start, 3)
    report["workers"] = args.workers
    report["batch_size"] = batch_size
    report["cache"] = "enabled" if args.cache_path else "disabled"
    output.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(report, indent=2) + "\n"
    if output.suffix == ".gz":
        output.write_bytes(gzip.compress(content.encode(), mtime=0))
    else:
        output.write_text(content)
    print(f"Completed in {report['elapsed_seconds']} s. Report: {output}", flush=True)


if __name__ == "__main__":
    main()
