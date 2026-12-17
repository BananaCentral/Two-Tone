import unittest

from two_tone import Battle, Stats, dawn_spec, enemy_spec, soul_spec


class DawnOverflowTests(unittest.TestCase):
    def battle(self, two_dawns=False):
        allies = [dawn_spec(), soul_spec()]
        if two_dawns:
            allies.append(dawn_spec("dawn2"))
        return Battle(allies, [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])

    def turn(self, battle, uid):
        battle.units[uid].action_progress = 1
        if battle.start_turn(uid):
            battle.end_turn()

    def ultimate(self, battle, uid="dawn"):
        battle.units[uid].energy = 100
        battle.act(uid, "investment_ultimate", "soul")

    def test_overflow_activates_before_restore_and_expires_on_dawn_turns(self):
        battle = self.battle()
        battle.skill_points = 7
        self.ultimate(battle)
        self.assertEqual(battle.skill_points, 10)
        self.assertEqual(battle.units["soul"].action_progress, 1)
        battle._change_sp(2, "test", "soul")
        self.turn(battle, "soul")
        self.turn(battle, "enemy")
        self.assertEqual(battle.skill_points, 12)
        self.turn(battle, "dawn")
        self.assertEqual(battle.skill_points, 12)
        self.turn(battle, "dawn")
        self.assertEqual(battle.skill_points, 12)
        battle._change_sp(3, "test", "soul")
        self.assertEqual(battle.skill_points, 12)
        battle._change_sp(-6, "test", "soul")
        self.assertEqual(battle.skill_points, 6)
        battle._change_sp(3, "test", "soul")
        self.assertEqual(battle.skill_points, 7)

    def test_recast_refreshes_and_current_turn_does_not_tick(self):
        battle = self.battle()
        battle.units["dawn"].action_progress = 1
        battle.start_turn("dawn")
        self.ultimate(battle)
        battle.end_turn()
        self.assertEqual(battle.units["dawn"].investment_overflow_turns, 2)
        self.turn(battle, "dawn")
        self.ultimate(battle)
        self.assertEqual(battle.units["dawn"].investment_overflow_turns, 2)
        self.turn(battle, "dawn")
        self.assertEqual(battle.units["dawn"].investment_overflow_turns, 1)

    def test_multiple_sources_and_stun(self):
        battle = self.battle(two_dawns=True)
        self.ultimate(battle)
        self.ultimate(battle, "dawn2")
        self.turn(battle, "dawn")
        battle.units["dawn"].stunned_turns = 1
        self.turn(battle, "dawn")
        self.assertGreater(battle.skill_points, battle.max_skill_points)
        self.turn(battle, "dawn2")
        self.turn(battle, "dawn2")
        self.assertGreater(battle.skill_points, battle.max_skill_points)

    def test_spending_overflow_and_disabled_component(self):
        from dataclasses import replace
        battle = self.battle()
        self.ultimate(battle)
        before = battle.skill_points
        battle._change_sp(-1, "test", "soul")
        self.assertEqual(battle.skill_points, before - 1)
        dawn = replace(dawn_spec(), disabled_mechanics=("dawn.investment_ultimate.overflow",))
        battle = Battle([dawn, soul_spec()], [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        battle.skill_points = 7
        self.ultimate(battle)
        self.assertEqual(battle.skill_points, 7)


if __name__ == "__main__":
    unittest.main()
