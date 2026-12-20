import unittest

from phase1_balance_benchmark import FULL_TEST_SEEDS, run_balance
from rating_runner import DEFAULT_SEEDS
from rune_shortlist_benchmark import run_shortlist


class BenchmarkSeedTests(unittest.TestCase):
    def test_default_performance_tests_use_ten_seeds(self):
        self.assertEqual(DEFAULT_SEEDS, tuple(range(10)))
        self.assertEqual(FULL_TEST_SEEDS, DEFAULT_SEEDS)
        self.assertEqual(run_balance.__defaults__[0], DEFAULT_SEEDS)
        self.assertEqual(run_shortlist.__defaults__[0], DEFAULT_SEEDS)
        self.assertEqual(DEFAULT_SEEDS[:5], tuple(range(5)))
        self.assertEqual(DEFAULT_SEEDS[5:], tuple(range(5, 10)))


if __name__ == "__main__":
    unittest.main()
