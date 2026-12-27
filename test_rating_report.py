import unittest

from benchmark_config import PHASE1_LINEUPS
from reborn.native_engine import ENEMIES


class BenchmarkConfigTests(unittest.TestCase):
    def test_lineups_use_supported_enemies(self):
        self.assertTrue(PHASE1_LINEUPS)
        for lineup in PHASE1_LINEUPS.values():
            self.assertTrue(lineup)
            self.assertTrue(set(lineup).issubset(ENEMIES))
