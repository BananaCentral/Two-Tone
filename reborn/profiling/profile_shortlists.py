"""Measure cold shortlist variants with optional parent-process profiling."""
import argparse
import cProfile
import json
from collections import defaultdict
from pathlib import Path
import pstats
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import hierarchical_performance as h


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shortlist", choices=("current", "reduced"), default="current")
    parser.add_argument("--seeds", type=int, default=25)
    parser.add_argument("--workers", type=int, default=9)
    parser.add_argument("--profile", type=Path, help="Write parent-process cProfile data")
    args = parser.parse_args()
    if args.seeds < 1 or args.workers < 1:
        parser.error("Seeds and workers must be positive")
    h.DISCOVERY_BATTLES = args.seeds
    if args.shortlist == "reduced":
        h.TEAM_TOP, h.RUNE_TOP, h.STAT_TOP, h.CHARACTER_STAT_TOP = 7, 5, 3, 3
    times = defaultdict(float)
    original = h.Hierarchy.stage

    def timed_stage(self, kind, *pos, **kw):
        start = perf_counter()
        try:
            return original(self, kind, *pos, **kw)
        finally:
            times[kind] += perf_counter() - start

    h.Hierarchy.stage = timed_stage
    store = h.Store(None)
    profiler = cProfile.Profile() if args.profile else None
    start = perf_counter()
    try:
        if profiler:
            profiler.enable()
        with h.Hierarchy(store, workers=args.workers) as runner:
            result = runner.complete()
        if profiler:
            profiler.disable()
            profiler.dump_stats(str(args.profile))
        print(json.dumps({"wall_seconds": round(perf_counter() - start, 3),
                          "stage_seconds": {k: round(v, 3) for k, v in times.items()},
                          "reuse": result["reuse"]}, indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    main()
