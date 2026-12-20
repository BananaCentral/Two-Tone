import random
import unittest
from unittest.mock import patch

from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import TEST_PROFILES, _perform_ally_turn, _weighted_soul_enhances
from runes import Rune, equip_runes
from two_tone import soul_spec


class WeightedEnhanceTests(unittest.TestCase):
    def make_battle(self, sp=3, recycle=False):
        soul = soul_spec()
        if recycle:
            soul = equip_runes(soul, [Rune("recycle", ("hp", "speed", "physical_defense"))] * 4).unit
        battle = Phase1Battle([soul], phase1_enemies(["monkey"]))
        battle.target_rng = random.Random(0)
        battle.action_rng = random.Random(0)
        battle.skill_points = sp
        battle.units["soul"].action_progress = 1
        return battle

    def test_weight_boundaries_and_affordability(self):
        class FixedRoll:
            def __init__(self, value):
                self.value = value

            def randint(self, low, high):
                assert low <= self.value <= high
                return self.value

        for sp, draw, count, total in [(1, 40, 1, 40), (2, 40, 1, 40),
                                      (3, 41, 3, 70), (4, 70, 3, 70),
                                      (5, 71, 5, 90), (7, 90, 5, 90),
                                      (7, 40, 1, 90), (7, 70, 3, 90)]:
            battle = self.make_battle(sp)
            battle.action_rng = FixedRoll(draw)
            self.assertEqual(_weighted_soul_enhances(battle, "soul"), count)
            self.assertEqual(battle.events[-1]["amount"]["draw_range"], [1, total])
            self.assertTrue(all(int(k) <= sp for k in battle.events[-1]["amount"]["weights"]))

    def test_skill_commits_to_selected_count_even_with_recycle(self):
        battle = self.make_battle(3, recycle=True)
        with patch("rating_runner._weighted_action", return_value="skill") as action, \
             patch("rating_runner._weighted_soul_enhances", return_value=3) as count:
            _perform_ally_turn(battle, "soul", TEST_PROFILES["balanced"])
        self.assertEqual(action.call_count, 1)
        self.assertEqual(count.call_count, 1)
        enhances = [e for e in battle.events if e["event_type"] == "action.resolved"
                    and e["mechanic_id"] == "soul.enhance"]
        self.assertEqual(len(enhances), 3)
        self.assertIsNone(battle.active_actor_id)
        self.assertEqual(battle.skill_points, 3)  # Recycle +2, Basic +1

    def test_zero_sp_has_no_skill(self):
        with self.assertRaises(ValueError):
            _weighted_soul_enhances(self.make_battle(0), "soul")


if __name__ == "__main__":
    unittest.main()
