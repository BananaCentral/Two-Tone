import unittest

from two_tone import Battle, Stats, enemy_spec, soul_spec


class SoulKitTests(unittest.TestCase):
    def test_enhance_grants_energy_immediately_and_changes_shape(self):
        enemies = [enemy_spec(str(i), str(i), Stats(1000, 20, 0, 0, 20, 0)) for i in range(5)]
        for stacks, shape, count in [(1, "single", 1), (3, "blast", 3), (5, "aoe", 5)]:
            with self.subTest(stacks=stacks):
                b = Battle([soul_spec()], enemies)
                soul = b.units["soul"]
                soul.energy = 0
                b.skill_points = stacks
                soul.action_progress = 1
                self.assertTrue(b.start_turn("soul"))
                for n in range(1, stacks + 1):
                    b.act("soul", "enhance")
                    self.assertEqual(soul.energy, 20 * n)
                b.act("soul", "basic", "2")
                action = next(e for e in reversed(b.events)
                              if e["event_type"] == "action.resolved" and e["mechanic_id"] == "soul.basic_attack")
                self.assertEqual(action["target_shape"], shape)
                self.assertEqual(len(action["amount"]["target_ids"]), count)
                self.assertEqual(soul.energy, min(100, 20 * stacks + 10))
                self.assertEqual(soul.enhance_stacks, 0)

    def test_follow_up_spends_one_charge_per_ally_attack_and_refills(self):
        from two_tone import dawn_spec
        b = Battle([soul_spec(), dawn_spec()], [
            enemy_spec(str(i), str(i), Stats(1000, 20, 0, 0, 20, 0)) for i in range(3)])
        soul = b.units["soul"]
        b._attack(b.units["dawn"], ["0", "1", "2"], "true", 4,
                  mechanic_id="test.ally", distribution="full")
        self.assertEqual(soul.follow_up_charges, 4)
        action = next(e for e in b.events if e["event_type"] == "action.resolved"
                      and e["mechanic_id"] == "soul.follow_up")
        self.assertEqual(action["amount"]["damage_distribution"], "distributed")
        soul.energy = 100
        b.act("soul", "lethal_slash")
        self.assertEqual(soul.follow_up_charges, 5)


if __name__ == "__main__":
    unittest.main()
