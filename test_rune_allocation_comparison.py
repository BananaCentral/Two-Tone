import unittest

from rune_allocation_comparison import allocation, compare
from runes import balanced_runes
from rune_synergy import synergy_runes


class RuneAllocationComparisonTests(unittest.TestCase):
    def test_allocation_modes_preserve_sets(self):
        sets = ("eternal_sun",) * 2 + ("recycle",) * 2
        self.assertEqual(allocation("logan", sets, 3, "balanced"), balanced_runes(sets, 3))
        self.assertEqual(allocation("logan", sets, 3, "targeted"), synergy_runes("logan", sets, 3))
        with self.assertRaises(ValueError):
            allocation("logan", sets, 3, "unknown")

    def test_rejects_invalid_inputs(self):
        with self.assertRaises(ValueError):
            compare([], workers=1)
        with self.assertRaises(ValueError):
            compare([0, 0], workers=1)
