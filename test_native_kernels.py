import random
import unittest

import two_tone


@unittest.skipIf(two_tone._native_adjust_damage is None, "Optional native extension is not built")
class NativeKernelTests(unittest.TestCase):
    def test_rounding_matches_python_including_fallback(self):
        rng = random.Random(541)
        for _ in range(3000):
            n, d = rng.randint(-10**12, 10**12), rng.randint(1, 10**6)
            self.assertEqual(two_tone.round_ratio(n, d), two_tone._python_round_ratio(n, d))
        self.assertEqual(two_tone.round_ratio(10**100, 3), 10**100 // 3)
        with self.assertRaises(ValueError):
            two_tone.round_ratio(1, 0)

    def test_damage_adjustment_matches_python(self):
        rng = random.Random(712)
        for _ in range(3000):
            damage = rng.randint(0, 100000)
            vulnerability = rng.randint(-200, 500)
            fortified = rng.randint(0, 50)
            after = two_tone._python_round_ratio(damage * (100 + vulnerability), 100)
            final = two_tone._python_round_ratio(after * (100 - fortified), 100)
            self.assertEqual(two_tone._native_adjust_damage(damage, vulnerability, fortified),
                             (after, final))
        self.assertIs(two_tone._native_adjust_damage(10**100, 0, 0), NotImplemented)
