"""Bulk scheduling and cache access for the Phase 1 shortlist benchmark."""

from collections import defaultdict
from contextlib import closing, nullcontext
import hashlib
import json
import sqlite3

from balance_cache import _scoped_values
from rating_report import PHASE1_LINEUPS
from rune_benchmark import encounter_tier


def _run_group(requests):
    """Run missing seeds for one loadout across encounters in a worker."""
    from rune_shortlist_benchmark import _battle_batch

    results = []
    for index, job, seeds in requests:
        team, loadouts, override, label, profile = job
        values = []
        for seed in seeds:
            row = _battle_batch((team, loadouts, override, label, profile, (seed,), None))
            values.append(bool(row[-2]))
        results.append((index, seeds, values))
    return results


def execute_phase(pool, jobs, cache):
    """Preserve battle identities while batching IPC and SQLite operations."""
    if not jobs:
        return []
    requests = []
    groups = defaultdict(list)
    cache_keys = []
    scopes = {}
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
            scopes[scope_key] = _scoped_values(versions.get("balance_values"), team, runes)
        identity = [["win_only_v2", team, loadouts, override, label, profile], scopes[scope_key]]
        cache_keys.append(hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest())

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

        for index, (job, seeds) in enumerate(requests):
            team, loadouts, override, _, _ = job
            key = cache_keys[index]
            missing = tuple(seed for seed in seeds if key is None or seed not in found[key])
            if missing:
                group = (tuple(team), tuple((n, tuple(loadouts[n])) for n in team), override)
                groups[group].append((index, job, missing))

        values = [dict(found.get(key, {})) if key is not None else {} for key in cache_keys]
        batches = groups.values() if pool is None else pool.map(_run_group, groups.values(), chunksize=1)
        if pool is None:
            batches = map(_run_group, batches)
        writes = []
        for batch in batches:
            for index, seeds, outcomes in batch:
                values[index].update(zip(seeds, outcomes))
                if db is not None:
                    writes.extend((version, cache_keys[index], seed, json.dumps(outcome))
                                  for seed, outcome in zip(seeds, outcomes))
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
