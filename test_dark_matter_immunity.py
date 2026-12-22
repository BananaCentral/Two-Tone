import unittest
from fractions import Fraction

from runes import Rune, equip_runes
from two_tone import Battle, Stats, dawn_spec, enemy_spec, lily_spec, soul_spec


def dark(spec, pieces=4):
    return equip_runes(spec, [Rune("Dark Matter", ("hp", "speed", "physical_defense"))] * pieces).unit


class DarkMatterImmunityTests(unittest.TestCase):
    def battle(self, pieces=4):
        return Battle([dark(dawn_spec(), pieces), dark(lily_spec()), soul_spec()], [
            enemy_spec(uid, uid, Stats(10000, 20, 4, 4, 20)) for uid in ("e1", "e2")])

    def test_delay_scales_with_living_enemy_count(self):
        for count, percent in ((1, 100), (2, 80), (3, 80), (4, 60), (5, 60)):
            for pieces in (2, 4):
                with self.subTest(count=count, pieces=pieces):
                    enemies = [enemy_spec(f"e{i}", f"e{i}", Stats(10000, 20, 4, 4, 20))
                               for i in range(count)]
                    b = Battle([dark(dawn_spec(), pieces), soul_spec()], enemies)
                    b.units["dawn"].energy = 100
                    b.act("dawn", "investment_ultimate", "soul")
                    expected = Fraction(-percent * (pieces // 2), 200)
                    for enemy in enemies:
                        self.assertEqual(b.units[enemy.unit_id].action_progress, expected)
                        self.assertIn(enemy.unit_id, b.dark_matter_immunity)

    def test_immune_enemies_count_but_defeated_enemies_do_not(self):
        enemies = [enemy_spec(f"e{i}", f"e{i}", Stats(10000, 20, 4, 4, 20))
                   for i in range(4)]
        b = Battle([dark(dawn_spec()), soul_spec()], enemies)
        b.units["e3"].current_hp = 0
        b.units["e3"].downed = True
        b.dark_matter_immunity["e2"] = b.rune_turns["e2"]
        b.units["dawn"].energy = 100
        b.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(b.units["e0"].action_progress, Fraction(-4, 5))
        self.assertEqual(b.units["e2"].action_progress, 0)
        self.assertNotIn("e3", b.dark_matter_immunity)

    def test_immunity_shared_across_wearers_and_expires_per_target(self):
        b = self.battle()
        b.units["dawn"].energy = 100
        b.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(b.units["e1"].action_progress, Fraction(-4, 5))
        b.units["lily"].energy = 100
        b.act("lily", "primordial_energy")
        self.assertEqual(b.units["e1"].action_progress, Fraction(-4, 5))
        b.units["e1"].action_progress = 1
        self.assertTrue(b.start_turn("e1"))
        b.end_turn()
        self.assertIn("e1", b.dark_matter_immunity)
        self.assertIn("e2", b.dark_matter_immunity)
        b.units["e1"].action_progress = 1
        self.assertTrue(b.start_turn("e1"))
        b.end_turn()
        self.assertNotIn("e1", b.dark_matter_immunity)
        self.assertIn("e2", b.dark_matter_immunity)
        b.units["dawn"].energy = 100
        b.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(b.units["e1"].action_progress, Fraction(-4, 5))
        self.assertEqual(b.units["e2"].action_progress, Fraction(-4, 5))

    def test_half_strength_and_stunned_turn_expiry(self):
        b = self.battle(2)
        b.units["dawn"].energy = 100
        b.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(b.units["e1"].action_progress, Fraction(-2, 5))
        b.units["e1"].stunned_turns = 1
        b.units["e1"].action_progress = 1
        self.assertFalse(b.start_turn("e1"))
        self.assertIn("e1", b.dark_matter_immunity)
        b.units["e1"].stunned_turns = 1
        b.units["e1"].action_progress = 1
        self.assertFalse(b.start_turn("e1"))
        self.assertNotIn("e1", b.dark_matter_immunity)
        self.assertIn("e2", b.dark_matter_immunity)


if __name__ == "__main__":
    unittest.main()
