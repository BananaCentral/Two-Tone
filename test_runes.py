import unittest

from runes import BASE_VALUES, Rune, balanced_runes, equip_runes, scale_effect
from two_tone import soul_spec


class RuneTests(unittest.TestCase):
    def test_stat_values_and_equipped_base(self):
        rune = Rune("A", ("attack", "hp", "speed"))
        equipped = equip_runes(soul_spec(), [rune] * 4)
        self.assertEqual(equipped.bonuses, {
            "hp": 100, "attack": 20, "physical_defense": 0,
            "magical_defense": 0, "speed": 20, "critical_chance": 0})
        self.assertEqual(equipped.unit.stats.attack, 40)
        self.assertEqual(equipped.unit.stats.hp, 200)
        self.assertEqual(soul_spec().stats.attack, 20)

    def test_set_strengths(self):
        def rune(key):
            return Rune(key, ("hp", "speed", "attack"))
        for keys, expected in [
            ("AAAA", {"A": 100}), ("AAAB", {"A": 50}),
            ("AABB", {"A": 50, "B": 50}), ("AABC", {"A": 50}),
            ("ABCD", {}), ("AAA", {"A": 50}), ("AA", {"A": 50}),
            ("AB", {}), ("A", {}), ("", {}),
        ]:
            self.assertEqual(equip_runes(soul_spec(), map(rune, keys)).set_strengths, expected)

    def test_invalid_runes(self):
        for stats in (("hp", "speed"), ("hp", "unknown"), ("speed",), ("attack", "speed", "hp")):
            with self.assertRaises(ValueError):
                Rune("A", ("hp", *stats))
        with self.assertRaises(ValueError):
            Rune("", ("hp", "speed", "attack"))
        with self.assertRaises(ValueError):
            equip_runes(soul_spec(), [Rune("A", ("hp", "speed", "attack"))] * 5)

    def test_balanced_rotation(self):
        totals = dict.fromkeys(BASE_VALUES, 0)
        for seed in range(len(BASE_VALUES)):
            for rune in balanced_runes(["A"] * 4, seed):
                for stat, value in rune.bonuses().items():
                    totals[stat] += value
        for stat, value in totals.items():
            self.assertEqual(value, (BASE_VALUES[stat] / 4 if stat == "critical_chance" else (BASE_VALUES[stat] + 2) // 4) * 12)

    def test_effect_scaling(self):
        self.assertEqual(scale_effect(25, 50), 13)
        self.assertEqual(scale_effect(2, 50), 1)
        self.assertEqual(scale_effect(40, 100), 40)
        with self.assertRaises(ValueError):
            scale_effect(20, 25)


if __name__ == "__main__":
    unittest.main()
