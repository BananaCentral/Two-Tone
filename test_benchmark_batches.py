import sqlite3
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmark_batches import execute_phase
from rune_shortlist_benchmark import _battle_batch
from rune_benchmark import encounter_tier
from rating_report import PHASE1_LINEUPS
from phase1_balance_benchmark import cached_formation_contexts


class BenchmarkBatchTests(unittest.TestCase):
    def test_identical_effective_loadouts_share_only_matching_battles(self):
        team = ("dawn", "dylan", "logan", "soul")
        loads = {name: ("sharpness",) * 4 for name in team}
        a = ("dylan", (("hp", "attack", "speed"),) * 4)
        b = ("dylan", (("speed", "attack", "hp"),) * 4)
        jobs = [(team, loads, override, "monkeys", profile, (0, 1), None)
                for override in (a, b) for profile in ("balanced", "skill_focused")]
        expected = [_battle_batch(job) for job in jobs]
        from rating_runner import run_weighted_battle
        with patch("rune_shortlist_benchmark.run_weighted_battle",
                   wraps=run_weighted_battle) as battle:
            self.assertEqual(execute_phase(None, jobs, None), expected)
            self.assertEqual(battle.call_count, 4)

    def test_rust_cold_counts_stream_chunks_and_share_equivalent_specs(self):
        team = ("dawn", "dylan", "logan", "soul")
        loads = {name: ("sharpness",) * 4 for name in team}
        layouts = (("dylan", (("hp", "attack", "speed"),) * 4),
                   ("dylan", (("speed", "attack", "hp"),) * 4))
        seeds = tuple(range(5))
        jobs = [(team, loads, layout, label, profile, seeds, None)
                for layout in layouts for label in ("monkeys", "slimes")
                for profile in ("balanced", "skill_focused")]

        def outcomes(team, loadouts, override, label, profile, seeds):
            return [(seed + (label == "slimes") + (profile == "skill_focused")) % 2 == 0
                    for seed in seeds]

        expected = [(team, loads, override, encounter_tier(PHASE1_LINEUPS[label]),
                     sum(outcomes(team, loads, override, label, profile, seeds)), len(seeds))
                    for team, loads, override, label, profile, seeds, _ in jobs]
        for parallel in (False, True):
            metrics = {}
            with patch("reborn.parity.native_engine.battle_values", side_effect=outcomes) as battle:
                if parallel:
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        actual = execute_phase(pool, jobs, None, engine="rust", batch_size=2,
                                               metrics=metrics)
                else:
                    actual = execute_phase(None, jobs, None, engine="rust", batch_size=2,
                                           metrics=metrics)
            self.assertEqual(actual, expected)
            self.assertEqual(metrics, {"requested": 40, "executed": 20, "shared_results": 20})
            self.assertEqual(battle.call_count, 12)

    def test_formation_plan_cache_respects_source_and_target(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = (str(Path(directory) / "cache.sqlite3"), {"all": "v1"})
            plan = {"dylan": [("dylan", "dawn", "logan", "soul")]}
            with patch("phase1_balance_benchmark.formation_contexts", return_value=plan) as build:
                self.assertEqual(cached_formation_contexts(5, cache), plan)
                self.assertEqual(cached_formation_contexts(5, cache), plan)
                cached_formation_contexts(4, cache)
                cached_formation_contexts(5, (cache[0], {"all": "v2"}))
                self.assertEqual(build.call_count, 3)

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
