import random
import unittest
from fractions import Fraction

from two_tone import _advance_timeline


class TimelineOptimizationTests(unittest.TestCase):
    def test_integer_comparison_matches_fraction_reference(self):
        rng = random.Random(451)
        for _ in range(1000):
            cycle = rng.randint(1, 100)
            state = tuple((rng.randint(1, 100), Fraction(rng.randint(-50, 100), rng.randint(1, 100)))
                          for _ in range(rng.randint(1, 10)))
            rates = tuple(Fraction(speed, cycle) for speed, _ in state)
            elapsed = max(Fraction(0), min((1 - p) / r for (_, p), r in zip(state, rates)))
            expected = (elapsed, tuple(p + r * elapsed for (_, p), r in zip(state, rates)))
            self.assertEqual(_advance_timeline(cycle, state), expected)


if __name__ == "__main__":
    unittest.main()
