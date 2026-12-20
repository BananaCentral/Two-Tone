import unittest
from dataclasses import replace

from two_tone import Battle, Stats, dawn_spec, enemy_spec, soul_spec


class DawnInvestmentTests(unittest.TestCase):
    def battle(self, disabled=()):
        dawn = replace(dawn_spec(), disabled_mechanics=disabled)
        return Battle([dawn, soul_spec()], [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])

    def test_base_stats(self):
        self.assertEqual(dawn_spec().stats, Stats(100, 30, 2, 6, 30, 0))

    def test_trust_fund_and_basic_energy(self):
        battle = self.battle()
        self.assertEqual((battle.skill_points, battle.max_skill_points), (5, 7))
        dawn = battle.units["dawn"]
        battle._basic(dawn, "enemy")
        self.assertEqual(dawn.energy, 52)
        self.assertEqual(battle.skill_points, 6)
        disabled = self.battle(("dawn.investment_passive",))
        self.assertEqual((disabled.skill_points, disabled.max_skill_points), (3, 5))

    def test_sponsor_restores_energy_and_refunds_sp(self):
        battle = self.battle()
        dawn = battle.units["dawn"]
        battle._sponsor(dawn, "soul")
        self.assertEqual(dawn.energy, 52)
        self.assertEqual(battle.skill_points, 5)
        self.assertEqual(battle.units["soul"].next_basic_amplification_percent, 100)

    def test_investment_advances_and_grants_team_energy_and_sp(self):
        battle = self.battle()
        self.assertEqual(battle.units["dawn"].energy, 32)
        battle.units["dawn"].energy = 80
        battle.units["soul"].energy = 90
        battle.skill_points = 6
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 0)
        self.assertEqual(battle.units["soul"].energy, 100)
        self.assertEqual(battle.units["soul"].action_progress, 1)
        self.assertEqual(battle.skill_points, 7)
        grants = [e for e in battle.events if e["mechanic_id"] == "dawn.investment_ultimate.energy"]
        self.assertEqual({e["target_id"] for e in grants}, {"soul"})
        self.assertTrue(all(e["actor_id"] == "dawn" and e["caused_by"] for e in grants))

    def test_downed_allies_are_not_granted_energy(self):
        battle = self.battle()
        battle.units["soul"].downed = True
        battle.units["dawn"].energy = 80
        with self.assertRaises(ValueError):
            battle.act("dawn", "investment_ultimate", "dawn")
        with self.assertRaises(ValueError):
            battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["soul"].energy, 40)
        self.assertEqual(battle.units["dawn"].energy, 80)

    def test_sponsor_and_investment_cannot_target_dawn(self):
        battle = self.battle()
        battle.units["dawn"].action_progress = 1
        battle.start_turn("dawn")
        battle.units["dawn"].energy = 80
        actions = {a["action"]: a for a in battle.available_actions("dawn")}
        for action in ("sponsor", "investment_ultimate"):
            self.assertEqual(actions[action]["targets"], ["soul"])
            with self.assertRaises(ValueError):
                battle.act("dawn", action, "dawn")
        self.assertEqual(battle.skill_points, 5)
        self.assertEqual(battle.units["dawn"].energy, 80)

    def test_no_other_living_ally_blocks_ultimate_checks(self):
        from enemy_controller import Phase1Battle
        from rating_runner import check_all_ultimates
        battle = Phase1Battle([dawn_spec(), soul_spec()], [
            enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        battle.units["soul"].downed = True
        battle.units["dawn"].energy = 80
        check_all_ultimates(battle, {"ultimate": 100})
        self.assertEqual(battle.units["dawn"].energy, 80)
        self.assertFalse(any(e["event_type"] == "ultimate.check" for e in battle.events))

    def test_energy_component_can_be_disabled(self):
        battle = self.battle(("dawn.investment_ultimate.energy",))
        battle.units["dawn"].energy = 80
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 0)
        self.assertEqual(battle.units["soul"].energy, 40)

    def test_energy_grant_requires_action_advance(self):
        battle = self.battle(("dawn.investment_ultimate.advance",))
        battle.units["dawn"].energy = 80
        battle.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(battle.units["dawn"].energy, 0)
        self.assertEqual(battle.units["soul"].energy, 40)

    def test_ultimate_requires_eighty_energy(self):
        battle = self.battle()
        battle.units["dawn"].energy = 79
        with self.assertRaises(ValueError):
            battle.act("dawn", "investment_ultimate", "soul")
        battle.units["dawn"].energy = 80
        battle.act("dawn", "investment_ultimate", "soul")


if __name__ == "__main__":
    unittest.main()
