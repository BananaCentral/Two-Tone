import unittest

from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES, run_weighted_battle
from rune_synergy import synergy_runes
from runes import equip_runes
from two_tone import round_ratio, round_value
from fractions import Fraction


class FastAttributionTests(unittest.TestCase):
    def test_integer_rounding_matches_fraction(self):
        for numerator in range(-31, 32):
            for denominator in (2, 4, 5, 10, 100):
                self.assertEqual(round_ratio(numerator, denominator),
                                 round_value(Fraction(numerator, denominator)))

    def test_fast_path_matches_verified_attribution(self):
        team = ("dawn", "luna", "logan", "tsunade")
        enemies = list(PHASE1_LINEUPS.values())[::3]
        for sets in (("dark_matter",) * 4, ("eternal_sun",) * 2 + ("unity",) * 2):
            for seed, lineup in enumerate(enemies):
                allies = [equip_runes(CHARACTER_FACTORIES[n](), synergy_runes(n, sets, seed)).unit
                          for n in team]
                profile = next(iter(TEST_PROFILES))
                verified = run_weighted_battle(allies, lineup, profile, seed=seed)
                fast = run_weighted_battle(allies, lineup, profile, seed=seed, fast_attribution=True)
                self.assertEqual(fast, verified)
