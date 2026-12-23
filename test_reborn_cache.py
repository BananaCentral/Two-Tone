from test_support import fixture_layout
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark_batches import execute_phase
from reborn.battle_cache import RustBattleCache


class RustCacheTests(unittest.TestCase):
    def test_persistence_and_invalidation(self):
        team = ("dawn", "dylan", "logan", "soul")
        gear = {name: ("sharpness",) * 4 for name in team}
        override = ("dylan", fixture_layout(('hp', 'attack', 'speed', 'physical_defense')))
        jobs = [(team, gear, override, "monkeys", "balanced", tuple(range(5)), None)]

        def outcomes(team, gear, override, label, profile, seeds):
            return [seed % 2 == 0 for seed in seeds]

        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "cache.sqlite3")
            cache = RustBattleCache(path, "v1")
            with patch("reborn.native_engine.battle_values", side_effect=outcomes) as run:
                cold_metrics, warm_metrics = {}, {}
                cold = execute_phase(None, jobs, cache, engine="rust", batch_size=2, metrics=cold_metrics)
                self.assertEqual(run.call_count, 3)
                warm = execute_phase(None, jobs, cache, engine="rust", batch_size=2, metrics=warm_metrics)
                self.assertEqual(cold, warm)
                self.assertEqual(run.call_count, 3)
                self.assertEqual(warm_metrics["cached"], 5)
                self.assertEqual(warm_metrics["executed"], 0)
                execute_phase(None, jobs, RustBattleCache(path, "v2"), engine="rust", batch_size=2)
                self.assertEqual(run.call_count, 6)
                changed = [(*jobs[0][:5], (10, 11), None)]
                execute_phase(None, changed, cache, engine="rust", batch_size=2)
                self.assertEqual(run.call_count, 7)
                changed = [(*jobs[0][:3], "slimes", *jobs[0][4:])]
                execute_phase(None, changed, cache, engine="rust", batch_size=2)
                self.assertEqual(run.call_count, 10)


if __name__ == "__main__":
    unittest.main()
