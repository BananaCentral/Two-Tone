"""Optional elapsed-time calibration for independent benchmark workers."""

from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
from time import perf_counter

from benchmark_batches import _run_group, _scheduled_groups


def tune_execution(max_workers):
    """Time identical pilot workloads; discard pilot outcomes from ratings."""
    if max_workers < 1:
        raise ValueError("Worker limit must be positive")
    groups = defaultdict(list)
    for team in (("dylan", "logan", "shade", "lily"), ("dawn", "soul", "aurora", "tsunade")):
        loadouts = {name: ("sharpness", "sharpness", "thorns", "thorns") for name in team}
        for label in ("monkeys", "tiger_unicorn_monkey_goblin", "bear_unicorn_goblin_slime"):
            for profile in ("balanced", "basic_focused", "skill_focused"):
                groups[team].append((0, (team, loadouts, None, label, profile), tuple(range(8))))
    candidates = sorted({max(1, max_workers // 2), max_workers})
    timings = []
    for workers in candidates:
        for size in (16, 64, 128):
            # Use the same number of battles for every candidate.
            batches = _scheduled_groups(groups, max_battles=size)
            start = perf_counter()
            if workers == 1:
                list(map(_run_group, batches))
            else:
                with ProcessPoolExecutor(workers) as pool:
                    list(pool.map(_run_group, batches, chunksize=1))
            timings.append((perf_counter() - start, workers, size))
    _, workers, size = min(timings)
    return workers, size
