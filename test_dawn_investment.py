import unittest
from dataclasses import replace

from two_tone import Battle, Stats, dawn_spec, enemy_spec, soul_spec


class DawnInvestmentTests(unittest.TestCase):
    def battle(self, disabled=()):
        dawn = replace(dawn_spec(), disabled_mechanics=disabled)
        return Battle([dawn, soul_spec()], [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])

    def test_investment_advances_and_grants_team_energy_and_sp(self):
        battle = self.battle()
        self.assertEqual(battle.units["dawn"].energy, 36)
        battle.units["dawn"].energy = 90
        battle.units["soul"].energy = 90
        battle.skill_points = 6
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 10)
        self.assertEqual(battle.units["soul"].energy, 100)
        self.assertEqual(battle.units["soul"].action_progress, 1)
        self.assertEqual(battle.skill_points, 7)
        grants = [e for e in battle.events if e["mechanic_id"] == "dawn.investment_ultimate.energy"]
        self.assertEqual({e["target_id"] for e in grants}, {"dawn", "soul"})
        self.assertTrue(all(e["actor_id"] == "dawn" and e["caused_by"] for e in grants))

    def test_downed_allies_are_not_granted_energy(self):
        battle = self.battle()
        battle.units["soul"].downed = True
        battle.units["dawn"].energy = 90
        battle.act("dawn", "investment_ultimate", "dawn")
        self.assertEqual(battle.units["soul"].energy, 40)
        self.assertEqual(battle.units["dawn"].energy, 10)

    def test_energy_component_can_be_disabled(self):
        battle = self.battle(("dawn.investment_ultimate.energy",))
        battle.units["dawn"].energy = 90
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 0)
        self.assertEqual(battle.units["soul"].energy, 40)

    def test_energy_grant_requires_action_advance(self):
        battle = self.battle(("dawn.investment_ultimate.advance",))
        battle.units["dawn"].energy = 90
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 0)
        self.assertEqual(battle.units["soul"].energy, 40)

    def test_ultimate_requires_ninety_energy(self):
        battle = self.battle()
        battle.units["dawn"].energy = 89
        with self.assertRaises(ValueError):
            battle.act("dawn", "investment_ultimate", "soul")
        battle.units["dawn"].energy = 90
        battle.act("dawn", "investment_ultimate", "soul")


if __name__ == "__main__":
    unittest.main()
