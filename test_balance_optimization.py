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

    def test_selective_source_fingerprints(self):
        import shutil
        from balance_cache import source_fingerprint
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory)
            for source in root.glob("*.py"):
                shutil.copy(source, copy / source.name)
            before = {kind: source_fingerprint(copy, kind) for kind in ("combat", "reference")}
            with (copy / "content_tags.py").open("a") as stream:
                stream.write("\n# Catalog documentation change\n")
            (copy / "unrelated.py").write_text("VALUE = 1\n")
            for kind in before:
                self.assertEqual(before[kind], source_fingerprint(copy, kind))
            with (copy / "two_tone.py").open("a") as stream:
                stream.write("\n# Combat source changed\n")
            for kind in before:
                self.assertNotEqual(before[kind], source_fingerprint(copy, kind))

    def test_compact_events_preserve_outcomes_and_reference_quota(self):
        from reference_quota import run_reference_battle
        from enemy_controller import Phase1Battle, phase1_enemies
        from unittest.mock import patch
        label = next(iter(PHASE1_LINEUPS))
        names = sorted(CHARACTER_FACTORIES)[:4]
        for seed in range(5):
            allies = [equip_runes(CHARACTER_FACTORIES[name](),
                                  balanced_runes(["aftermath", "aftermath", "dark_matter", "dark_matter"], seed)).unit
                      for name in names]
            detailed = run_weighted_battle(allies, PHASE1_LINEUPS[label], "balanced", seed=seed)
            compact = run_weighted_battle(allies, PHASE1_LINEUPS[label], "balanced",
                                          seed=seed, outcome_only=True)
            self.assertEqual(compact["outcome"], detailed["outcome"])
            self.assertEqual(compact["completed_turns"], detailed["completed_turns"])
        def full_battle(*args, **kwargs):
            kwargs["compact_events"] = False
            return Phase1Battle(*args, **kwargs)
        for seed in range(3):
            fast = run_reference_battle(PHASE1_LINEUPS[label], "balanced", seed=seed)
            with patch("reference_quota.Phase1Battle", side_effect=full_battle):
                full = run_reference_battle(PHASE1_LINEUPS[label], "balanced", seed=seed)
            self.assertEqual(fast, full)
