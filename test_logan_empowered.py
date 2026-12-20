import unittest

from two_tone import Battle, Stats, dylan_spec, enemy_spec, logan_spec


def make_battle():
    return Battle([logan_spec(), dylan_spec()],
                  [enemy_spec("e", "Enemy", Stats(1000, 20, 4, 4, 20))])


def take_turn(battle, uid):
    battle.units[uid].action_progress = 1
    assert battle.start_turn(uid)
    battle.end_turn()


class LoganTests(unittest.TestCase):
    def test_blood_pact_empowers_team_and_expires_per_recipient(self):
        battle = make_battle()
        logan = battle.units["logan"]
        dylan = battle.units["dylan"]
        logan.current_hp = 50
        dylan.current_hp = 10
        battle._siphon(dylan, 100, "test")
        self.assertEqual(dylan.current_hp, 25)
        logan.energy = logan.spec.ultimate_cost
        battle.act("logan", "blood_thirst")
        self.assertIn("logan", logan.blood_pact_boosts)
        self.assertIn("logan", dylan.blood_pact_boosts)
        self.assertTrue(battle.units["e"].taunts)
        battle._siphon(dylan, 100, "test")
        self.assertEqual(dylan.current_hp, 45)
        take_turn(battle, "dylan")
        self.assertEqual(dylan.blood_pact_boosts["logan"]["remaining_turns"], 1)
        take_turn(battle, "dylan")
        self.assertFalse(dylan.blood_pact_boosts)
        self.assertIn("logan", logan.blood_pact_boosts)
        battle._siphon(dylan, 100, "test")
        self.assertEqual(dylan.current_hp, 50)

    def test_recast_refreshes_and_blood_shield_remains_full(self):
        battle = make_battle()
        logan = battle.units["logan"]
        logan.energy = logan.spec.ultimate_cost
        battle.act("logan", "blood_thirst")
        take_turn(battle, "dylan")
        logan.energy = logan.spec.ultimate_cost
        battle.act("logan", "blood_thirst")
        self.assertEqual(battle.units["dylan"].blood_pact_boosts["logan"]["remaining_turns"], 2)
        before = logan.current_hp
        logan.action_progress = 1
        self.assertTrue(battle.start_turn("logan"))
        battle.act("logan", "blood_shield")
        self.assertEqual(logan.current_hp, before - 30)
        self.assertEqual(logan.shields[-1].amount, 30)
        self.assertEqual(battle.units["dylan"].shields[-1].amount, 30)
