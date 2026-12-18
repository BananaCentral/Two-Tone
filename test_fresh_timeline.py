from fractions import Fraction
import random
import unittest

from two_tone import _advance_timeline


class FreshTimelineTests(unittest.TestCase):
    def test_cached_transition_matches_exact_arithmetic(self):
        rng = random.Random(107)
        for _ in range(300):
            cycle = rng.randint(1, 50)
            state = tuple((rng.randint(1, 60), Fraction(rng.randint(-10, 15), 16))
                          for _ in range(rng.randint(1, 9)))
            rates = [Fraction(speed, cycle) for speed, _ in state]
            elapsed = max(Fraction(0), min((1 - progress) / rate
                                           for (_, progress), rate in zip(state, rates)))
            expected = (elapsed, tuple(progress + rate * elapsed
                                       for (_, progress), rate in zip(state, rates)))
            self.assertEqual(_advance_timeline(cycle, state), expected)
            self.assertEqual(_advance_timeline(cycle, state), expected)
