import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark_batches import execute_phase
from rune_shortlist_benchmark import _battle_batch


class BenchmarkBatchTests(unittest.TestCase):
    def test_bulk_cache_matches_legacy_and_fills_only_missing_seeds(self):
        team = ("dawn", "dylan", "logan", "soul")
        loadouts = {name: ("sharpness",) * 4 for name in team}
        override = ("dylan", (("hp", "attack", "speed"),) * 4)
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "cache.sqlite3")
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE battles (version TEXT, job TEXT, seed INTEGER, "
                           "result TEXT, PRIMARY KEY (version, job, seed))")
            cache = (path, {"win_only_v2": "test", "all": "test", "balance_values": None})
            jobs = [(team, loadouts, override, label, profile, (0, 1), cache)
                    for label in ("monkeys", "slimes")
                    for profile in ("balanced", "skill_focused")]
            # Populate only seed 0 using the original per-battle cache path.
            for job in jobs:
                _battle_batch((*job[:5], (0,), cache))
            expected = [_battle_batch((*job[:5], job[5], None)) for job in jobs]
            self.assertEqual(execute_phase(None, jobs, cache), expected)
            with patch("benchmark_batches._run_group", side_effect=AssertionError("cache miss")):
                self.assertEqual(execute_phase(None, jobs, cache), expected)
            self.assertEqual(execute_phase(None, jobs, None), expected)


if __name__ == "__main__":
    unittest.main()
