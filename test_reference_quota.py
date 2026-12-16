import unittest
from fractions import Fraction

from rating_runner import quota_face_value
from reference_quota import run_reference_battle, run_reference_grunt_suite


class ReferenceQuotaTests(unittest.TestCase):
    def test_base_face_values(self):
        self.assertEqual(
            {category: quota_face_value(20, category)
             for category in ("passive", "basic", "skill", "ultimate")},
            {"passive": 10, "basic": 15, "skill": 25, "ultimate": 35},
        )

    def test_seeded_battle_is_reproducible(self):
        args = (["monkey"] * 5, "balanced")
        self.assertEqual(run_reference_battle(*args, seed=42),
                         run_reference_battle(*args, seed=42))

    def test_profile_quotas_match_ability_uses(self):
        result = run_reference_grunt_suite(["slime"] * 5, seeds=range(3))
        values = {k: quota_face_value(20, k)
                  for k in ("passive", "basic", "skill", "ultimate")}
        means = []
        for profile in result["profiles"].values():
            self.assertEqual(profile["completed_battles"], 3)
            expected = Fraction(sum(profile["ability_uses"][k] * v
                                    for k, v in values.items()), 4 * 3)
            self.assertEqual(Fraction(profile["exact_mean"]), expected)
            means.append(expected)
        self.assertEqual(Fraction(result["exact_quota"]), sum(means) / 3)

    def test_duplicate_seeds_are_rejected(self):
        with self.assertRaises(ValueError):
            run_reference_grunt_suite(["monkey"] * 5, seeds=[0, 0])


if __name__ == "__main__":
    unittest.main()
