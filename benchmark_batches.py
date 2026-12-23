"""Bulk scheduling and cache access for the Phase 1 shortlist benchmark."""

from collections import defaultdict, deque
from contextlib import nullcontext

from rating_report import PHASE1_LINEUPS
from encounters import encounter_tier



def _run_rust_counts(requests):
    """Return counts only. The cold shortlist never needs individual outcomes."""
    from reborn.native_engine import battle_values
    return [(index, sum(battle_values(*job, seeds)), len(seeds))
            for index, job, seeds in requests]


def _rust_cold_counts(pool, jobs, batch_size, metrics, cache=None):
    """Deduplicate complete configurations and stream bounded batches."""
    from rune_shortlist_benchmark import _equipped_team
    variants, specs, representatives, aliases = {}, {}, {}, {}
    groups = defaultdict(list)
    common_seeds = tuple(jobs[0][5])
    for index, (team, loadouts, override, label, profile, _, _) in enumerate(jobs):
        group = (tuple(team), tuple((n, tuple(loadouts[n])) for n in team), override)
        if group not in variants:
            equipped = _equipped_team(*group, 0)
            variants[group] = specs.setdefault(equipped, len(specs))
        identity = (variants[group], label, profile)
        if identity in representatives:
            aliases[index] = representatives[identity]
        else:
            representatives[identity] = index
            groups[group].append((index, (team, loadouts, override, label, profile)))

    def batches():
        for requests in groups.values():
            batch, size = [], 0
            for index, job in requests:
                for start in range(0, len(common_seeds), batch_size):
                    part = common_seeds[start:start + batch_size]
                    if batch and size + len(part) > batch_size:
                        yield batch
                        batch, size = [], 0
                    batch.append((index, job, part))
                    size += len(part)
            if batch:
                yield batch

    counts = [0] * len(jobs)
    executed = cached = 0
    if cache is not None:
        from reborn.battle_cache import config_digest, seeds_digest
        configs = {index: config_digest(*job) for group in groups.values() for index, job in group}
        seed_hashes = {start: seeds_digest(common_seeds[start:start + batch_size])
                       for start in range(0, len(common_seeds), batch_size)}
        seed_keys = {common_seeds[start:start + batch_size]: digest
                     for start, digest in seed_hashes.items()}

    def collect(result, batch, store):
        for (index, wins, _), (_, _, part) in zip(result, batch):
            counts[index] += wins
            if store is not None:
                store.put(configs[index], seed_keys[part], wins)

    def misses(batch, store):
        nonlocal executed, cached
        missing = []
        for index, job, part in batch:
            wins = store.get(configs[index], seed_keys[part]) if store is not None else None
            if wins is None:
                missing.append((index, job, part))
                executed += len(part)
            else:
                counts[index] += wins
                cached += len(part)
        return missing

    with (cache.open() if cache is not None else nullcontext(None)) as store:
        pending = deque()
        for batch in batches():
            batch = misses(batch, store)
            if not batch:
                continue
            if pool is None:
                collect(_run_rust_counts(batch), batch, store)
            else:
                pending.append((pool.submit(_run_rust_counts, batch), batch))
                if len(pending) >= 32:
                    future, submitted = pending.popleft()
                    collect(future.result(), submitted, store)
        while pending:
            future, submitted = pending.popleft()
            collect(future.result(), submitted, store)
        if store is not None:
            store.flush()
    for index, representative in aliases.items():
        counts[index] = counts[representative]
    if metrics is not None:
        requested = len(jobs) * len(common_seeds)
        metrics.update(requested=requested, executed=executed,
                       shared_results=requested-executed-cached)
        if cache is not None:
            metrics["cached"] = cached
    return [(team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), counts[index],
             len(common_seeds))
            for index, (team, loadouts, override, label, _, _, _) in enumerate(jobs)]


def execute_phase(pool, jobs, cache, *, batch_size=64, engine="rust", metrics=None):
    """Preserve battle identities while batching IPC and SQLite operations."""
    if batch_size < 1:
        raise ValueError("Batch size must be positive")
    if engine != "rust":
        raise ValueError("Only the Rust battle engine is supported")
    if engine == "rust" and cache is not None:
        from reborn.battle_cache import RustBattleCache
        if not isinstance(cache, RustBattleCache):
            raise ValueError("Rust runs require a RustBattleCache")
    if not jobs:
        return []
    if engine == "rust":
        if all(job[5] == jobs[0][5] for job in jobs):
            return _rust_cold_counts(pool, jobs, batch_size, metrics, cache)
        groups = defaultdict(list)
        for index, job in enumerate(jobs):
            groups[tuple(job[5])].append((index, job))
        results, totals = [None] * len(jobs), defaultdict(int)
        for group in groups.values():
            partial = {}
            rows = _rust_cold_counts(pool, [job for _, job in group], batch_size, partial, cache)
            for (index, _), row in zip(group, rows):
                results[index] = row
            for key, value in partial.items():
                totals[key] += value
        if metrics is not None:
            metrics.update(totals)
        return results
