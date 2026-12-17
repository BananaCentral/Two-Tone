import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from balance_cache import cached_batch, prepare_cache
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import run_weighted_battle
from runes import balanced_runes, equip_runes


class BalanceOptimizationTests(unittest.TestCase):
    def test_cache_reuses_seeds_and_separates_jobs(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = prepare_cache(Path(directory) / "cache.sqlite3")
            calls = []

            def compute(seed):
                calls.append(seed)
                return {"value": seed * 2}

            self.assertEqual(cached_batch(cache, ["a"], [2, 1], compute),
                             [{"value": 4}, {"value": 2}])
            cached_batch(cache, ["a"], [1, 2, 3], compute)
            cached_batch(cache, ["b"], [1], compute)
            self.assertEqual(calls, [2, 1, 3, 1])

    def test_outcome_only_matches_detailed_battles(self):
        names = sorted(CHARACTER_FACTORIES)[:4]
        label = next(iter(PHASE1_LINEUPS))
        for seed in (0, 1, 7):
            allies = [equip_runes(CHARACTER_FACTORIES[name](),
                                  balanced_runes(["dark_matter"] * 4, seed)).unit
                      for name in names]
            detailed = run_weighted_battle(allies, PHASE1_LINEUPS[label], "balanced", seed=seed)
            with patch("rating_runner.attribute_hpi", side_effect=AssertionError("HPI called")):
                fast = run_weighted_battle(allies, PHASE1_LINEUPS[label], "balanced",
                                           seed=seed, outcome_only=True)
            self.assertEqual(fast["outcome"], detailed["outcome"])
            self.assertEqual(fast["completed_turns"], detailed["completed_turns"])
