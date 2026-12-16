import unittest

from runes import Rune, equip_runes, scale_effect
from two_tone import soul_spec


class RuneTests(unittest.TestCase):
    def test_stat_values_and_equipped_base(self):
        rune = Rune("A", "attack", ("hp", "speed"))
        equipped = equip_runes(soul_spec(), [rune] * 3)
        self.assertEqual(equipped.bonuses, {
            "hp": 75, "attack": 30, "physical_defense": 0,
            "magical_defense": 0, "speed": 15})
        self.assertEqual(equipped.unit.stats.attack, 50)
        self.assertEqual(equipped.unit.stats.hp, 175)
        self.assertEqual(soul_spec().stats.attack, 20)

    def test_set_strengths(self):
        def rune(key):
            return Rune(key, "hp", ("attack", "speed"))
        for keys, expected in [
            ("AAA", {"A": 100}), ("AAB", {"A": 50, "B": 25}),
            ("ABC", {"A": 25, "B": 25, "C": 25}),
            ("AA", {"A": 50}), ("A", {"A": 25}), ("", {}),
        ]:
            self.assertEqual(equip_runes(soul_spec(), map(rune, keys)).set_strengths, expected)

    def test_invalid_runes(self):
        with self.assertRaises(ValueError):
            Rune("A", "hp", ("hp", "speed"))
        with self.assertRaises(ValueError):
            Rune("A", "hp", ("attack", "attack"))
        with self.assertRaises(ValueError):
            Rune("A", "unknown", ("attack", "speed"))
        with self.assertRaises(ValueError):
            equip_runes(soul_spec(), [Rune("A", "hp", ("attack", "speed"))] * 4)

    def test_effect_scaling(self):
        self.assertEqual(scale_effect(50, 25), 13)
        self.assertEqual(scale_effect(2, 25), 1)
        self.assertEqual(scale_effect(40, 50), 20)
        self.assertEqual(scale_effect(20, 100), 20)
        with self.assertRaises(ValueError):
            scale_effect(20, 75)


if __name__ == "__main__":
    unittest.main()
