"""Deterministic serial or process-based execution of independent battles."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import os
from typing import Iterable


def default_workers() -> int:
    available = os.cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        available = min(available, len(os.sched_getaffinity(0)))
    try:
        with open("/sys/fs/cgroup/cpu.max", encoding="ascii") as cpu_max:
            quota, period = cpu_max.read().split()
        if quota != "max":
            available = min(available, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    return max(1, min(8, available))


def _weighted_batch(job):
    from rating_runner import run_weighted_battle
    allies, enemies, profile, seeds, include_events = job
    return [run_weighted_battle(allies, enemies, profile, seed=seed,
                                include_events=include_events) for seed in seeds]


def _reference_batch(job):
    from reference_quota import run_reference_battle
    enemies, profile, seeds = job
    return [run_reference_battle(enemies, profile, seed=seed) for seed in seeds]


class BattleExecutor:
    """Reuse a process pool across profiles and encounters.

    Results retain input seed order. Each battle owns its random streams.
    HPI attribution is always performed by run_weighted_battle.
    """

    def __init__(self, workers: int = 1):
        if workers < 1:
            raise ValueError("workers must be positive")
        self.workers = workers
        self.pool = None

    def __enter__(self):
        if self.workers > 1:
            self.pool = ProcessPoolExecutor(max_workers=self.workers)
        return self

    def __exit__(self, exc_type, exc, traceback):
        if self.pool is not None:
            self.pool.shutdown(wait=True, cancel_futures=True)
            self.pool = None

    def _map(self, function, prefix, seeds, suffix=()):
        seeds = list(seeds)
        if not seeds:
            return []
        # Several small batches per worker balance short and long fights.
        size = min(10, max(1, (len(seeds) + self.workers * 4 - 1) // (self.workers * 4)))
        jobs = [(*prefix, seeds[i:i + size], *suffix)
                for i in range(0, len(seeds), size)]
        batches = map(function, jobs) if self.pool is None else self.pool.map(function, jobs)
        return [result for batch in batches for result in batch]

    def weighted(self, allies: Iterable, enemies: Iterable[str], profile: str,
                 seeds: Iterable[int], *, include_events: bool = False):
        return self._map(_weighted_batch, (list(allies), list(enemies), profile),
                         seeds, (include_events,))

    def reference(self, enemies: Iterable[str], profile: str, seeds: Iterable[int]):
        return self._map(_reference_batch, (list(enemies), profile), seeds)
