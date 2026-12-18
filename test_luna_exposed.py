import unittest

from two_tone import Battle, Stats, enemy_spec, luna_spec


class LunaExposedTests(unittest.TestCase):
    def make_battle(self):
        battle = Battle([luna_spec()], [
            enemy_spec("target", "Target", Stats(10000, 20, 0, 0, 20))])
        battle.max_skill_points = 20
        battle.skill_points = 20
        return battle

    def test_stacks_to_two_and_refreshes_linked_effects(self):
        battle = self.make_battle()
        luna, target = battle.units["luna"], battle.units["target"]
        for count in range(1, 3):
            battle._luna_exposed(luna)
            self.assertEqual(len(target.exposed_stacks), count)
            self.assertEqual(target.vulnerability_percent, 20 * count)
        battle._tick_marks(target)
        self.assertTrue(all(s.remaining_turns == 1 for s in target.exposed_stacks))
        battle._luna_exposed(luna)
        self.assertEqual(len(target.exposed_stacks), 2)
        self.assertEqual(target.vulnerability_percent, 40)
        self.assertTrue(all(s.remaining_turns == 2 for s in target.exposed_stacks))
        self.assertTrue(all(v.remaining_turns == 2 for v in target.vulnerability_effects))
        battle._tick_marks(target)
        battle._tick_marks(target)
        self.assertEqual(target.vulnerability_percent, 0)
        self.assertFalse(target.exposed_stacks)

    def test_vulnerability_applies_to_all_damage_types(self):
        for damage_type in ("physical", "magical", "mixed", "true"):
            with self.subTest(damage_type=damage_type):
                battle = self.make_battle()
                for _ in range(2):
                    battle._luna_exposed(battle.units["luna"])
                target = battle.units["target"]
                start = len(battle.events)
                battle._attack(battle.units["luna"], ["target"], damage_type, 4,
                               mechanic_id="test.attack", distribution="full",
                               target_shape="single")
                damage = [event for event in battle.events[start:]
                          if event["event_type"] == "health.damage"
                          and event["mechanic_id"] == "test.attack"]
                self.assertEqual(len(damage), 1)
                self.assertEqual(damage[0]["amount"]["applied"], 28)
                self.assertEqual(damage[0]["amount"]["vulnerability_percent"], 40)
