import unittest
from dataclasses import replace

from runes import Rune, equip_runes
from two_tone import Battle, Stats, enemy_spec, soul_spec


class EternalSunTests(unittest.TestCase):
    def battle(self, pieces=4, cost=100, disabled=False):
        unit = equip_runes(replace(soul_spec(), ultimate_cost=cost),
                           [Rune("Eternal Sun", ("hp", "speed", "physical_defense"))] * pieces).unit
        if disabled:
            unit = replace(unit, disabled_mechanics=("rune.eternal_sun",))
        return Battle([unit], [enemy_spec("enemy", "Enemy", Stats(10000, 20, 4, 4, 20))])

    @staticmethod
    def begin(b):
        b.units["soul"].action_progress = 1
        assert b.start_turn("soul")

    def test_cost_and_original_starting_energy(self):
        for pieces, cost, energy in ((1, 100, 40), (2, 100, 40), (4, 100, 40)):
            battle = self.battle(pieces)
            self.assertEqual(battle.units["soul"].spec.ultimate_cost, cost)
            self.assertEqual(battle.units["soul"].energy, energy)
        self.assertEqual(self.battle(cost=150).units["soul"].spec.ultimate_cost, 150)
        self.assertEqual(self.battle(cost=5).units["soul"].spec.ultimate_cost, 5)
        self.assertEqual(self.battle(disabled=True).units["soul"].spec.ultimate_cost, 100)

    def test_basic_does_not_trigger_and_skill_cooldown(self):
        b = self.battle()
        soul = b.units["soul"]
        self.begin(b)
        b.act("soul", "basic", "enemy")
        self.assertEqual(soul.energy, 50)
        self.assertEqual(b.rune_state("soul")["eternal_sun"]["cooldown"], 0)
        self.begin(b)
        b.act("soul", "enhance")
        self.assertEqual(soul.energy, 90)  # 50 + 20 Enhance + 20 Eternal Sun
        self.assertEqual(b.rune_state("soul")["eternal_sun"]["cooldown"], 1)
        b.end_turn()
        for _ in range(1):
            self.begin(b)
            self.assertFalse(b._rune_ready(soul, "eternal_sun"))
            b.act("soul", "enhance")
            b.end_turn()
        self.begin(b)
        self.assertTrue(b._rune_ready(soul, "eternal_sun"))

    def test_skill_and_free_repeated_skill(self):
        b = self.battle(pieces=2)
        self.begin(b)
        b.act("soul", "enhance")
        self.assertEqual(b.units["soul"].energy, 70)  # 40 + 20 Enhance + 10 Eternal Sun
        b.act("soul", "enhance")
        self.assertEqual(b.units["soul"].energy, 90)
        b.act("soul", "basic", "enemy")
        self.assertEqual(b.units["soul"].energy, 100)

    def test_ultimate_does_not_trigger_energy_or_cooldown(self):
        b = self.battle()
        soul = b.units["soul"]
        b._change_energy(soul, 1000, "test")
        b.act("soul", "lethal_slash")
        self.assertEqual(soul.energy, 0)
        self.assertTrue(b._rune_ready(soul, "eternal_sun"))
        with self.assertRaises(ValueError):
            b.act("soul", "lethal_slash")

    def test_disabled_and_invalid_actions_do_not_trigger(self):
        b = self.battle(disabled=True)
        self.begin(b)
        b.act("soul", "basic", "enemy")
        self.assertEqual(b.units["soul"].energy, 50)
        b = self.battle()
        self.begin(b)
        with self.assertRaises(ValueError):
            b.act("soul", "basic", "missing")
        self.assertEqual(b.units["soul"].energy, 40)
        self.assertTrue(b._rune_ready(b.units["soul"], "eternal_sun"))


if __name__ == "__main__":
    unittest.main()
