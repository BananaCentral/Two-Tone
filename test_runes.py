import unittest

from runes import BASE_VALUES, Rune, balanced_runes, equip_runes, scale_effect
from combat_data import soul_spec
from test_support import equip_test_runes


class RuneTests(unittest.TestCase):
    def test_stat_values_and_equipped_base(self):
        rune = Rune("A", ("attack", "hp", "speed", "physical_defense"))
        equipped = equip_test_runes(soul_spec(), [rune])
        self.assertEqual(equipped.bonuses, {
            "hp": 16, "attack": 8, "physical_defense": 1,
            "magical_defense": 0, "speed": 4, "critical_chance": 0})
        self.assertEqual(equipped.unit.stats.attack, 28)
        self.assertEqual(equipped.unit.stats.hp, 96)
        self.assertEqual(soul_spec().stats.attack, 20)

    def test_set_strengths(self):
        def rune(key):
            return Rune(key, ("hp", "speed", "attack", "physical_defense"))
        for keys, expected in [
            ("AAAA", {"A": 100}), ("AAAB", {"A": 50}),
            ("AABB", {"A": 50, "B": 50}), ("AABC", {"A": 50}),
            ("ABCD", {}), ("AAA", {"A": 50}), ("AA", {"A": 50}),
            ("AB", {}), ("A", {}), ("", {}),
        ]:
            self.assertEqual(equip_test_runes(soul_spec(), map(rune, keys)).set_strengths, expected)

    def test_invalid_runes(self):
        for stats in (("hp", "speed"), ("hp", "unknown"), ("speed",), ("attack", "speed", "hp")):
            with self.assertRaises(ValueError):
                Rune("A", ("hp", *stats))
        with self.assertRaises(ValueError):
            Rune("", ("hp", "speed", "attack", "physical_defense"))
        with self.assertRaises(ValueError):
            equip_runes(soul_spec(), [Rune("A", ("hp", "speed", "attack", "physical_defense"))] * 5)
        with self.assertRaises(ValueError):
            equip_runes(soul_spec(), [Rune("A", ("hp", "speed", "attack", "physical_defense"))] * 2)

    def test_balanced_rotation(self):
        totals = dict.fromkeys(BASE_VALUES, 0)
        for seed in range(len(BASE_VALUES)):
            for rune in balanced_runes(["A"] * 4, seed):
                for stat, value in rune.bonuses().items():
                    totals[stat] += value
        for stat, value in totals.items():
            base = BASE_VALUES[stat]
            main = base * 0.4 if stat == "critical_chance" else int(base * 0.4 + 0.5)
            sub = base * 0.2 if stat == "critical_chance" else int(base * 0.2 + 0.5)
            self.assertEqual(value, 4 * main + 12 * sub)

    def test_effect_scaling(self):
        self.assertEqual(scale_effect(25, 50), 13)
        self.assertEqual(scale_effect(2, 50), 1)
        self.assertEqual(scale_effect(40, 100), 40)
        with self.assertRaises(ValueError):
            scale_effect(20, 25)


if __name__ == "__main__":
    unittest.main()
