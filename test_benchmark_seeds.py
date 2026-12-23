import unittest

from phase1_balance_benchmark import FULL_TEST_SEEDS, run_balance
from benchmark_config import DEFAULT_SEEDS
from rune_shortlist_benchmark import REBORN_TEST_SEEDS, run_shortlist


class BenchmarkSeedTests(unittest.TestCase):
    def test_unified_defaults_use_one_hundred_seeds(self):
        self.assertEqual(DEFAULT_SEEDS, tuple(range(10)))
        self.assertEqual(FULL_TEST_SEEDS, tuple(range(100)))
        self.assertEqual(run_balance.__defaults__[0], FULL_TEST_SEEDS)
        self.assertEqual(run_shortlist.__defaults__[0], REBORN_TEST_SEEDS)
        self.assertEqual(REBORN_TEST_SEEDS, tuple(range(100)))
        self.assertEqual(REBORN_TEST_SEEDS[:50], tuple(range(50)))
        self.assertEqual(REBORN_TEST_SEEDS[50:], tuple(range(50, 100)))
        self.assertEqual(DEFAULT_SEEDS[:5], tuple(range(5)))
        self.assertEqual(DEFAULT_SEEDS[5:], tuple(range(5, 10)))


if __name__ == "__main__":
    unittest.main()
