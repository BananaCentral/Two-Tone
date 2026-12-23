"""Calibrate Rust benchmark worker count and batch size."""
from concurrent.futures import ProcessPoolExecutor
from time import perf_counter

from benchmark_batches import _run_rust_counts
from benchmark_config import PROBE_TEAMS, TEST_PROFILES


def tune_execution(max_workers):
    if max_workers < 1:
        raise ValueError("Worker limit must be positive")
    jobs = []
    for team in PROBE_TEAMS:
        loadouts = {name: ("sharpness", "sharpness", "thorns", "thorns") for name in team}
        for label in ("monkeys", "tiger_unicorn_monkey_goblin", "bear_unicorn_goblin_slime"):
            for profile in TEST_PROFILES:
                jobs.append((len(jobs), (team, loadouts, None, label, profile), tuple(range(8))))
    timings = []
    for workers in sorted({max(1, max_workers // 2), max_workers}):
        for size in (16, 64, 128):
            batches = [jobs[i:i + size // 8] for i in range(0, len(jobs), size // 8)]
            start = perf_counter()
            if workers == 1:
                list(map(_run_rust_counts, batches))
            else:
                with ProcessPoolExecutor(workers) as pool:
                    list(pool.map(_run_rust_counts, batches, chunksize=1))
            timings.append((perf_counter() - start, workers, size))
    _, workers, size = min(timings)
    return workers, size
