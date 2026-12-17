import unittest
from dataclasses import replace

from runes import Rune, equip_runes
from two_tone import Battle, Stats, enemy_spec, soul_spec


class EternalSunTests(unittest.TestCase):
    def battle(self, pieces=4, cost=100, disabled=False):
        unit = equip_runes(replace(soul_spec(), ultimate_cost=cost),
                           [Rune("Eternal Sun", "hp", ("speed", "physical_defense"))] * pieces).unit
        if disabled:
            unit = replace(unit, disabled_mechanics=("rune.eternal_sun",))
        return Battle([unit], [enemy_spec("enemy", "Enemy", Stats(10000, 20, 4, 4, 20))])

    def test_cost_and_starting_energy(self):
        for pieces, cost, energy in ((1, 100, 40), (2, 90, 40), (4, 80, 40)):
            battle = self.battle(pieces)
            self.assertEqual(battle.units["soul"].spec.ultimate_cost, cost)
            self.assertEqual(battle.units["soul"].energy, energy)

    def test_starting_energy_uses_original_custom_cost(self):
        battle = self.battle(cost=150)
        self.assertEqual(battle.units["soul"].spec.ultimate_cost, 130)
        self.assertEqual(battle.units["soul"].energy, 60)

    def test_ultimate_threshold_spending_and_cap(self):
        battle = self.battle()
        soul = battle.units["soul"]
        battle._change_energy(soul, 1000, "test")
        self.assertEqual(soul.energy, 80)
        battle.act("soul", "lethal_slash")
        self.assertEqual(soul.energy, 0)
        battle._change_energy(soul, 79, "test")
        with self.assertRaises(ValueError):
            battle.act("soul", "lethal_slash")
        battle._change_energy(soul, 1, "test")
        battle.act("soul", "lethal_slash")
        self.assertEqual(soul.energy, 0)

    def test_floor_and_benchmark_ablation(self):
        self.assertEqual(self.battle(cost=15).units["soul"].spec.ultimate_cost, 1)
        self.assertEqual(self.battle(disabled=True).units["soul"].spec.ultimate_cost, 100)


if __name__ == "__main__":
    unittest.main()
