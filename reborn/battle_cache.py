"""Persistent cache of Rust win counts for exact configurations and seed chunks."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
CACHE_SCHEMA = 1


@dataclass(frozen=True)
class RustBattleCache:
    path: str
    version: str

    @classmethod
    def create(cls, path):
        name = ("twotone_reborn.dll" if sys.platform == "win32" else
                "libtwotone_reborn.dylib" if sys.platform == "darwin" else "libtwotone_reborn.so")
        digest = hashlib.sha256(f"rust-counts:{CACHE_SCHEMA}".encode())
        for source in (ROOT / "reborn/target/release" / name,
                       Path(__file__), Path(__file__).with_name("native_engine.py"),
                       *(ROOT / name for name in ("combat_data.py", "balance_parameters.py",
                           "benchmark_config.py", "content_tags.py", "runes.py", "rune_synergy.py",
                           "rating_report.py", "phase1_balance_benchmark.py", "rune_shortlist_benchmark.py",
                           "benchmark_batches.py", "encounters.py"))):
            digest.update(source.read_bytes())
        return cls(str(path), digest.hexdigest())

    @contextmanager
    def open(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=60)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS rust_counts "
                       "(version TEXT, config TEXT, seeds TEXT, wins INTEGER NOT NULL, "
                       "PRIMARY KEY(version, config, seeds)) WITHOUT ROWID")
            yield CountStore(db, self.version)
        finally:
            db.close()


class CountStore:
    def __init__(self, db, version):
        self.db, self.version = db, version
        self.writes = []

    def get(self, config, seeds):
        row = self.db.execute("SELECT wins FROM rust_counts WHERE version=? AND config=? AND seeds=?",
                              (self.version, config, seeds)).fetchone()
        return None if row is None else row[0]

    def put(self, config, seeds, wins):
        self.writes.append((self.version, config, seeds, wins))
        if len(self.writes) >= 512:
            self.flush()

    def flush(self):
        if self.writes:
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO rust_counts VALUES (?, ?, ?, ?)", self.writes)
            self.writes.clear()


def config_digest(team, loadouts, override, label, profile):
    from reborn.native_engine import equipment
    from rating_report import PHASE1_LINEUPS
    key = tuple((n, tuple(loadouts[n])) for n in team)
    gear = equipment(tuple(team), key, override)
    payload = (tuple(team), [[(r.set_id, r.stats) for r in slots] for slots in gear],
               PHASE1_LINEUPS[label], profile)
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def seeds_digest(seeds):
    return hashlib.sha256(json.dumps(seeds, separators=(",", ":")).encode()).hexdigest()
