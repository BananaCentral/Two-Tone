import unittest
import random
from unittest.mock import patch

from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import (TEST_PROFILES, check_all_ultimates,
                           ready_after_ultimate_checks, run_weighted_battle)
from runes import Rune, equip_runes
from two_tone import Battle, Stats, dawn_spec, enemy_spec, luna_spec, soul_spec


def timed_battle(allies, enemies):
    battle = Battle(allies, enemies)
    battle.action_rng = random.Random(0)
    battle.target_rng = random.Random(0)
    return battle


class UltimateTimingTests(unittest.TestCase):
    def test_checks_all_allies_on_enemy_and_ally_opportunities(self):
        enemy = enemy_spec("enemy", "Enemy", Stats(10000, 20, 4, 4, 20))
        battle = timed_battle([soul_spec(), dawn_spec()], [enemy])
        profile = {"ultimate": 100}
        for ready_actor in ("enemy", "soul"):
            battle.units[ready_actor].action_progress = 1
            battle.units["dawn"].energy = 100
            check_all_ultimates(battle, profile)
            self.assertEqual(battle.units["dawn"].energy, 0)
        checks = [e for e in battle.events if e["event_type"] == "ultimate.check"]
        self.assertEqual([e["actor_id"] for e in checks], ["dawn", "dawn"])

    def test_stunned_and_downed_units_do_not_use_ultimates(self):
        enemy = enemy_spec("enemy", "Enemy", Stats(10000, 20, 4, 4, 20))
        battle = timed_battle([soul_spec(), dawn_spec()], [enemy])
        for uid in ("soul", "dawn"):
            battle.units[uid].energy = 100
        battle.units["soul"].stunned_turns = 1
        battle.units["dawn"].downed = True
        check_all_ultimates(battle, {"ultimate": 100})
        self.assertFalse(any(e["event_type"] == "ultimate.check" for e in battle.events))

    def test_delay_refreshes_ready_units(self):
        luna = equip_runes(luna_spec(), [Rune("dark_matter", "hp", ("speed", "physical_defense"))] * 4).unit
        enemy = enemy_spec("enemy", "Enemy", Stats(10000, 20, 4, 4, 20))
        battle = timed_battle([luna], [enemy])
        battle.units["enemy"].action_progress = 1
        battle.units["luna"].energy = 100
        check_all_ultimates(battle, {"ultimate": 100})
        self.assertNotIn("enemy", ready_after_ultimate_checks(battle))

    def test_runner_checks_before_enemy_turn(self):
        seen = []
        def observe(battle, profile, policy):
            seen.extend(battle.units[uid].spec.side for uid in battle.ready_turns())
        with patch("rating_runner.check_all_ultimates", side_effect=observe):
            run_weighted_battle([dawn_spec()], ["tiger"], "balanced", seed=0)
        self.assertIn("enemy", seen)


if __name__ == "__main__":
    unittest.main()
