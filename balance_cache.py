"""Persistent, source-versioned cache for independent balance battles."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

SCHEMA_VERSION = 1


def prepare_cache(path):
    """Initialize the shared cache and fingerprint the simulator implementation."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    digest.update(f"{SCHEMA_VERSION}:{sys.version}".encode())
    root = Path(__file__).resolve().parent
    for source in sorted(root.glob("*.py")):
        if source.name.startswith("test_"):
            continue
        digest.update(source.name.encode())
        digest.update(source.read_bytes())
    with closing(sqlite3.connect(path, timeout=60)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS battles (
            version TEXT NOT NULL, job TEXT NOT NULL, seed INTEGER NOT NULL,
            result TEXT NOT NULL, PRIMARY KEY (version, job, seed))""")
        db.commit()
    return str(path), digest.hexdigest()


def cached_batch(cache, identity, seeds, compute):
    """Compute missing seeds only, preserving the caller's seed order."""
    if cache is None:
        return [compute(seed) for seed in seeds]
    path, version = cache
    job = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    seeds = list(seeds)
    with closing(sqlite3.connect(path, timeout=60)) as db:
        rows = db.execute("SELECT seed, result FROM battles WHERE version=? AND job=?",
                          (version, job)).fetchall()
        found = {seed: json.loads(value) for seed, value in rows}
        missing = [(seed, compute(seed)) for seed in seeds if seed not in found]
        if missing:
            with db:
                db.executemany("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?)",
                               [(version, job, seed, json.dumps(value))
                                for seed, value in missing])
            found.update(missing)
    return [found[seed] for seed in seeds]
