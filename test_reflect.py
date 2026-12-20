import unittest
from fractions import Fraction

from two_tone import Battle, Stats, enemy_spec, soul_spec


def make_battle():
    return Battle([soul_spec()], [enemy_spec("enemy", "Enemy", Stats(200, 100, 4, 4, 20))])


def reflected(battle):
    return [event for event in battle.events if event["event_type"] == "health.damage"
            and event["mechanic_id"] == "mechanic.reflect"]


class ReflectTests(unittest.TestCase):
    def test_shield_and_hp_count_and_true_damage_does_not_bounce(self):
        battle = make_battle()
        battle.apply_reflect("soul", 50, 2, "soul")
        battle.apply_reflect("enemy", 100, 2, "enemy")
        battle.grant_shield("soul", 60, "soul")
        battle._attack(battle.units["enemy"], ["soul"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        hits = reflected(battle)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["amount"]["applied"], 50)
        self.assertEqual(hits[0]["damage_type"], "true")
        self.assertEqual(battle.units["soul"].current_hp, 60)
        self.assertEqual(battle.units["enemy"].current_hp, 150)

    def test_overkill_excluded_even_when_defender_is_downed(self):
        battle = make_battle()
        battle.units["soul"].current_hp = 10
        battle.grant_shield("soul", 5, "soul")
        battle.apply_reflect("soul", 100, 1, "soul")
        battle._attack(battle.units["enemy"], ["soul"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        self.assertTrue(battle.units["soul"].downed)
        self.assertEqual(reflected(battle)[0]["amount"]["applied"], 15)

    def test_reductions_apply_before_capture_and_to_returned_damage(self):
        battle = make_battle()
        battle.units["soul"].fortified_percent = 50
        battle.units["enemy"].fortified_percent = 20
        battle.apply_reflect("soul", 50, 1, "soul")
        battle._attack(battle.units["enemy"], ["soul"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        self.assertEqual(reflected(battle)[0]["amount"]["applied"], 20)

    def test_timed_source_expires(self):
        battle = make_battle()
        battle.apply_reflect("soul", 50, 1, "soul")
        battle.units["soul"].action_progress = Fraction(1)
        self.assertTrue(battle.start_turn("soul"))
        battle.end_turn()
        self.assertEqual(battle.units["soul"].reflect_effects, [])

    def test_invalid_sources_and_values(self):
        battle = make_battle()
        for percent, turns in [(-1, 1), (0, 1), (50, 0), (-1.5, 1)]:
            with self.assertRaises(ValueError):
                battle.apply_reflect("soul", percent, turns, "soul")
        with self.assertRaises(ValueError):
            battle.apply_reflect("soul", 50, 1, "missing")


if __name__ == "__main__":
    unittest.main()
