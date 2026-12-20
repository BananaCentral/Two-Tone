import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from balance_cache import cached_batch, prepare_cache
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import run_weighted_battle
from runes import balanced_runes, equip_runes


class BalanceOptimizationTests(unittest.TestCase):
    def test_balance_rows_invalidate_only_affected_battles(self):
        import shutil
        from balance_cache import prepare_cache
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory) / "src"
            copy.mkdir()
            for source in root.glob("*.py"):
                shutil.copy(source, copy / source.name)
            path = Path(directory) / "cache.sqlite3"
            calls = []

            def run(cache, character, rune):
                return cached_batch(cache, ["win_only_v2", character, rune], [0],
                                    lambda seed: calls.append((character, rune)) or True,
                                    balance_scope=((character,), (rune,)))

            cache = prepare_cache(path, source_root=copy)
            run(cache, "soul", "thorns")
            run(cache, "logan", "amplify")
            tuning = copy / "balance_parameters.py"
            tuning.write_text(tuning.read_text().replace('"reflect": 20', '"reflect": 15'))
            updated = prepare_cache(path, source_root=copy)
            self.assertEqual(cache[1]["win_only_v2"], updated[1]["win_only_v2"])
            run(updated, "soul", "thorns")
            run(updated, "logan", "amplify")
            self.assertEqual(calls, [("soul", "thorns"), ("logan", "amplify"), ("soul", "thorns")])

            tuning.write_text(tuning.read_text().replace('"soul": (100, 20', '"soul": (105, 20'))
            updated = prepare_cache(path, source_root=copy)
            run(updated, "soul", "thorns")
            run(updated, "logan", "amplify")
            self.assertEqual(len(calls), 4)

            tuning.write_text(tuning.read_text().replace('"stun_chance": 40', '"stun_chance": 35'))
            updated = prepare_cache(path, source_root=copy)
            run(updated, "tsunade", "thorns")
            run(updated, "logan", "amplify")
            self.assertEqual(len(calls), 5)

            with (copy / "two_tone.py").open("a") as stream:
                stream.write("\n# Shared engine change\n")
            updated = prepare_cache(path, source_root=copy)
            run(updated, "logan", "amplify")
            self.assertEqual(len(calls), 6)

    def test_nonliteral_tuning_falls_back_to_whole_file(self):
        import shutil
        from balance_cache import _balance_values, source_fingerprint
        root = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory)
            for source in root.glob("*.py"):
                shutil.copy(source, copy / source.name)
            tuning = copy / "balance_parameters.py"
            with tuning.open("a") as stream:
                stream.write("\nEXTRA = 1\n")
            self.assertIsNone(_balance_values(copy))
            before = source_fingerprint(copy, "win_only_v2")
            tuning.write_text(tuning.read_text().replace('"reflect": 20', '"reflect": 15'))
            self.assertNotEqual(before, source_fingerprint(copy, "win_only_v2"))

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
            before = {kind: source_fingerprint(copy, kind) for kind in ("win_only_v1",)}
            (copy / "unrelated.py").write_text("VALUE = 1\n")
            for kind in before:
                self.assertEqual(before[kind], source_fingerprint(copy, kind))
            with (copy / "content_tags.py").open("a") as stream:
                stream.write("\n# Synergy catalog changed\n")
            for kind in before:
                self.assertNotEqual(before[kind], source_fingerprint(copy, kind))
            before = {kind: source_fingerprint(copy, kind) for kind in before}
            with (copy / "two_tone.py").open("a") as stream:
                stream.write("\n# Combat source changed\n")
            for kind in before:
                self.assertNotEqual(before[kind], source_fingerprint(copy, kind))
