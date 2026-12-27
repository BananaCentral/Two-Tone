import unittest

from runes import BASE_VALUES, Rune


class RuneTests(unittest.TestCase):
    def test_bonuses(self):
        rune = Rune("sharpness", ("attack", "hp", "speed", "physical_defense"))
        self.assertEqual(rune.bonuses(), {
            "hp": 16, "attack": 8, "physical_defense": 1,
            "magical_defense": 0, "speed": 4, "critical_chance": 0,
        })
        self.assertEqual(BASE_VALUES["critical_chance"], 10)

    def test_invalid_runes(self):
        for stats in (("hp", "speed"), ("hp", "hp", "attack", "speed"),
                      ("hp", "unknown", "attack", "speed")):
            with self.assertRaises(ValueError):
                Rune("sharpness", stats)
        with self.assertRaises(ValueError):
            Rune("", ("hp", "speed", "attack", "physical_defense"))
