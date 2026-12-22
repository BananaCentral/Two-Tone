"""Profile the cold rating coordinator and worker processes on Linux or macOS."""
import argparse
import cProfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import multiprocessing
from multiprocessing.util import Finalize
from pathlib import Path
import pstats
import sys
from time import perf_counter
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def start_worker_profile(folder):
    profiler = cProfile.Profile()
    profiler.enable()

    def save():
        profiler.disable()
        profiler.dump_stats(str(Path(folder) / f"worker-{os.getpid()}.prof"))

    Finalize(None, save, exitpriority=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--output-dir", type=Path, default=Path("/tmp/reborn-rating-profile"))
    args = parser.parse_args()
    if args.workers < 2 or args.seeds < 2:
        parser.error("Use at least two workers and two seeds")
    folder = args.output_dir.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if list(folder.glob("*.prof")):
        parser.error("Choose an empty profile directory")
    import rune_shortlist_benchmark as bench
    # Spawn keeps the parent's profiler out of workers.
    bench.ProcessPoolExecutor = partial(
        ProcessPoolExecutor, mp_context=multiprocessing.get_context("spawn"),
        initializer=start_worker_profile, initargs=(str(folder),))
    profiler = cProfile.Profile()
    start = perf_counter()
    profiler.enable()
    try:
        report = bench.run_shortlist(seeds=range(args.seeds), workers=args.workers, engine="rust")
    finally:
        profiler.disable()
        profiler.dump_stats(str(folder / "parent.prof"))
    print(json.dumps({"profiled_wall_seconds": round(perf_counter() - start, 3),
                      "execution_metrics": report["execution_metrics"]}, indent=2))
    workers = sorted(folder.glob("worker-*.prof"))
    if workers:
        pstats.Stats(*(str(p) for p in workers)).strip_dirs().sort_stats("cumulative").print_stats(20)
    print(f"Profiles saved in {folder}")


if __name__ == "__main__":
    main()
