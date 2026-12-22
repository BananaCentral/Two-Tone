"""Bulk scheduling and cache access for the Phase 1 shortlist benchmark."""

from collections import defaultdict, deque
from contextlib import closing, nullcontext
import hashlib
import json
import sqlite3
from time import process_time

from balance_cache import _scoped_values
from rating_report import PHASE1_LINEUPS
from rune_benchmark import encounter_tier
from runes import STAT_NAMES

_OBSERVED_COSTS = {}


def _run_group(requests, engine="python"):
    """Run missing seeds for one loadout across encounters in a worker."""
    if engine == "rust":
        from reborn.parity.native_engine import battle_values as _battle_values
    else:
        from rune_shortlist_benchmark import _battle_values

    results, timings = [], defaultdict(lambda: [0.0, 0])
    for index, job, seeds in requests:
        team, loadouts, override, label, profile = job
        start = process_time()
        values = _battle_values(team, loadouts, override, label, profile, seeds)
        elapsed = process_time() - start
        timings[label, profile][0] += elapsed
        timings[label, profile][1] += len(seeds)
        results.append((index, seeds, values))
    return results, dict(timings)


def _run_rust_group(requests):
    return _run_group(requests, "rust")


def _run_rust_counts(requests):
    """Return counts only. The cold shortlist never needs individual outcomes."""
    from reborn.parity.native_engine import battle_values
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
        from reborn.parity.battle_cache import config_digest, seeds_digest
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


def _scheduled_groups(groups, max_battles=64):
    """Bound worker batches to reduce the tail while keeping loadouts together."""
    batches = []
    for requests in groups.values():
        batch, count = [], 0
        for index, job, seeds in requests:
            for start in range(0, len(seeds), max_battles):
                part = seeds[start:start + max_battles]
                if batch and count + len(part) > max_battles:
                    batches.append(batch)
                    batch, count = [], 0
                batch.append((index, job, part))
                count += len(part)
        if batch:
            batches.append(batch)
    # Larger formations tend to cost more. Dispatch expensive batches first.
    def estimate(batch):
        return sum(len(seeds) * _OBSERVED_COSTS.get(
            (job[3], job[4]), len(PHASE1_LINEUPS[job[3]]) * 0.0001)
            for _, job, seeds in batch)
    return sorted(batches, key=lambda batch: -estimate(batch))


def execute_phase(pool, jobs, cache, *, batch_size=64, engine="python", metrics=None):
    """Preserve battle identities while batching IPC and SQLite operations."""
    if batch_size < 1:
        raise ValueError("Batch size must be positive")
    if engine not in ("python", "rust"):
        raise ValueError("Unknown battle engine")
    if engine == "rust" and cache is not None:
        from reborn.parity.battle_cache import RustBattleCache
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
    requests = []
    groups = defaultdict(list)
    cache_keys = []
    scopes, prefixes, suffixes = {}, {}, {}
    for index, (team, loadouts, override, label, profile, seeds, _) in enumerate(jobs):
        job = (team, loadouts, override, label, profile)
        requests.append((job, tuple(seeds)))
        if cache is None:
            cache_keys.append(None)
            continue
        versions = cache[1]
        runes = tuple(sorted({r for n in team for r in loadouts[n]}))
        scope_key = (tuple(team), runes)
        if scope_key not in scopes:
            scopes[scope_key] = json.dumps(
                _scoped_values(versions.get("balance_values"), team, runes), sort_keys=True)
        variant = (tuple(team), tuple((n, tuple(loadouts[n])) for n in team), override)
        if variant not in prefixes:
            prefixes[variant] = json.dumps(
                ["win_only_v2", team, loadouts, override], sort_keys=True)[:-1]
        if (label, profile) not in suffixes:
            suffixes[label, profile] = (json.dumps(label) + ", " + json.dumps(profile) + "], ")
        # Keep the exact JSON representation used by cached_batch.
        identity = "[" + prefixes[variant] + ", " + suffixes[label, profile] + scopes[scope_key] + "]"
        cache_keys.append(hashlib.sha256(identity.encode()).hexdigest())

    found = defaultdict(dict)
    version = cache[1]["win_only_v2"] if cache else None
    connection = closing(sqlite3.connect(cache[0], timeout=60)) if cache else nullcontext(None)
    with connection as db:
        if db is not None:
            keys = list(dict.fromkeys(cache_keys))
            for start in range(0, len(keys), 400):
                chunk = keys[start:start + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows = db.execute(
                    f"SELECT job, seed, result FROM battles WHERE version=? AND job IN ({placeholders})",
                    (version, *chunk))
                for key, seed, value in rows:
                    found[key][seed] = json.loads(value)

        # Different Rune labels or overrides can yield exactly the same
        # immutable combat specs. Share only battles with identical specs,
        # encounter, policy and seed, including the seed-dependent allocation.
        from rune_shortlist_benchmark import _equipped_team
        variant_ids, spec_ids, representatives = {}, {}, {}
        aliases = []
        for index, (job, seeds) in enumerate(requests):
            team, loadouts, override, _, _ = job
            key = cache_keys[index]
            missing = tuple(seed for seed in seeds if key is None or seed not in found[key])
            if missing:
                loadout_key = tuple((n, tuple(loadouts[n])) for n in team)
                group = (tuple(team), loadout_key, override)
                unique = []
                for seed in missing:
                    # Rust's selected and baseline layouts are fixed across seeds.
                    rotation = 0 if engine == "rust" else seed % len(STAT_NAMES)
                    variant = (*group, rotation)
                    if variant not in variant_ids:
                        specs = _equipped_team(*group, rotation)
                        variant_ids[variant] = spec_ids.setdefault(specs, len(spec_ids))
                    identity = (variant_ids[variant], job[3], job[4], seed)
                    if identity in representatives:
                        aliases.append((index, seed, representatives[identity]))
                    else:
                        representatives[identity] = index
                        unique.append(seed)
                if unique:
                    groups[group].append((index, job, tuple(unique)))

        values = [dict(found.get(key, {})) if key is not None else {} for key in cache_keys]
        if metrics is not None:
            metrics["requested"] = sum(len(seeds) for _, seeds in requests)
            metrics["executed"] = sum(len(seeds) for group in groups.values()
                                      for _, _, seeds in group)
            metrics["shared_results"] = len(aliases)
        scheduled = _scheduled_groups(groups, max_battles=batch_size)
        run_group = _run_rust_group if engine == "rust" else _run_group
        batches = (map(run_group, scheduled) if pool is None or not scheduled
                   else pool.map(run_group, scheduled, chunksize=1))
        writes = []
        timings = defaultdict(lambda: [0.0, 0])
        for batch, measurements in batches:
            for identity, (seconds, count) in measurements.items():
                timings[identity][0] += seconds
                timings[identity][1] += count
            for index, seeds, outcomes in batch:
                values[index].update(zip(seeds, outcomes))
                if db is not None:
                    writes.extend((version, cache_keys[index], seed, "true" if outcome else "false")
                                  for seed, outcome in zip(seeds, outcomes))
            if db is not None and len(writes) >= 5000:
                with db:
                    db.executemany("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?)", writes)
                writes.clear()
        for identity, (seconds, count) in timings.items():
            if count:
                _OBSERVED_COSTS[identity] = seconds / count
        for index, seed, representative in aliases:
            outcome = values[representative][seed]
            values[index][seed] = outcome
            if db is not None:
                writes.append((version, cache_keys[index], seed, "true" if outcome else "false"))
            if db is not None and len(writes) >= 5000:
                with db:
                    db.executemany("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?)", writes)
                writes.clear()
        if db is not None and writes:
            with db:
                db.executemany("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?)", writes)

    result = []
    for (job, seeds), outcomes in zip(requests, values):
        team, loadouts, override, label, _ = job
        result.append((team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]),
                       sum(outcomes[seed] for seed in seeds), len(seeds)))
    return result
