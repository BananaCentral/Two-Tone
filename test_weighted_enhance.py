import random
import unittest
from unittest.mock import patch

from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import TEST_PROFILES, _perform_ally_turn
from two_tone import soul_spec


class WeightedEnhanceTests(unittest.TestCase):
    def make_battle(self):
        battle = Phase1Battle([soul_spec()], phase1_enemies(["monkey"]))
        battle.target_rng = random.Random(0)
        battle.action_rng = random.Random(0)
        battle.units["soul"].action_progress = 1
        return battle

    def test_rerolls_after_each_enhance(self):
        battle = self.make_battle()
        with patch("rating_runner._weighted_action", side_effect=["skill", "skill", "basic"]) as roll:
            _perform_ally_turn(battle, "soul", TEST_PROFILES["balanced"])
        self.assertEqual(roll.call_count, 3)
        self.assertEqual(battle.skill_points, 2)
        self.assertIsNone(battle.active_actor_id)
        hits = [e for e in battle.events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "soul.basic_attack"]
        self.assertEqual(hits[0]["amount"]["calculated"], 45)

    def test_no_skill_when_points_exhausted(self):
        battle = self.make_battle()

        class HighestRoll:
            def randint(self, low, high):
                return high

        battle.action_rng = HighestRoll()
        _perform_ally_turn(battle, "soul", TEST_PROFILES["skill_focused"])
        choices = [e["amount"] for e in battle.events if e["event_type"] == "action.policy_selected"]
        self.assertEqual([c["selected"] for c in choices], ["skill", "skill", "skill", "basic"])
        self.assertEqual(choices[-1]["weights"], {"basic": 25})
        self.assertEqual(battle.skill_points, 1)


if __name__ == "__main__":
    unittest.main()
