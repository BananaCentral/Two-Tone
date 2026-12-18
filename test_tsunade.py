import unittest
from unittest.mock import patch

from enemy_controller import Phase1Battle
from rating_report import CHARACTER_FACTORIES
from rune_mixed_benchmark import configurations
from two_tone import Battle, Stats, enemy_spec, tsunade_spec


class TsunadeTests(unittest.TestCase):
    def battle(self):
        enemies = [enemy_spec(str(i), str(i), Stats(1000, 20, 12, 8, 20)) for i in range(3)]
        return Battle([tsunade_spec()], enemies)

    def test_stats_and_builds(self):
        self.assertEqual(CHARACTER_FACTORIES["tsunade"]().stats, Stats(150, 30, 4, 2, 10))
        builds = [sets for _, wearer, sets in configurations() if wearer == "tsunade" and sets]
        self.assertTrue(any(len(set(sets)) == 1 for sets in builds))
        self.assertTrue(any(len(set(sets)) == 2 for sets in builds))

    def test_momentum_advances_once_per_attack_action(self):
        b = self.battle()
        actor = b.units["tsunade"]
        b._basic(actor, "1")
        self.assertEqual(actor.action_progress, __import__("fractions").Fraction(1, 5))
        b._body_slam(actor, "1")
        self.assertEqual(actor.action_progress, __import__("fractions").Fraction(2, 5))
        actor.energy = 100
        b.act("tsunade", "thrash")
        self.assertEqual(actor.action_progress, __import__("fractions").Fraction(3, 5))

    def test_incoming_multi_hit_counts_attacker_once(self):
        b = self.battle()
        enemy = b.units["0"]
        b._attack(enemy, ["tsunade", "tsunade"], "physical", 4,
                  mechanic_id="enemy.multi_hit", distribution="full")
        self.assertEqual(b.units["tsunade"].action_progress, __import__("fractions").Fraction(1, 5))
        b._attack(b.units["1"], ["tsunade"], "physical", 4,
                  mechanic_id="enemy.basic_attack", distribution="full")
        self.assertEqual(b.units["tsunade"].action_progress, __import__("fractions").Fraction(2, 5))

    def test_basic_stun_and_resources(self):
        b = self.battle()
        actor = b.units["tsunade"]
        old_sp = b.skill_points
        with patch.object(b.mechanic_rng, "randint", return_value=1):
            b._basic(actor, "1")
        self.assertEqual(b.units["1"].stunned_turns, 1)
        self.assertEqual(actor.action_progress, __import__("fractions").Fraction(1, 5))
        self.assertEqual(b.skill_points, old_sp + 1)
        self.assertEqual(actor.energy, 50)

    def test_skill_full_blast_shreds_each_target_and_costs_sp(self):
        b = self.battle()
        old_sp = b.skill_points
        with patch.object(b.mechanic_rng, "randint", return_value=25) as roll:
            b._body_slam(b.units["tsunade"], "1")
        self.assertEqual(b.skill_points, old_sp - 1)
        for uid in ("0", "1", "2"):
            self.assertEqual(b.units[uid].effective_defenses, (9, 8))
            self.assertEqual(b.units[uid].shred_effects[0].remaining_turns, 2)
        self.assertEqual(roll.call_count, 1)
        self.assertEqual(b.units["tsunade"].action_progress, __import__("fractions").Fraction(1, 5))

    def test_body_slam_failed_roll_shreds_nobody(self):
        b = self.battle()
        with patch.object(b.mechanic_rng, "randint", return_value=26):
            b._body_slam(b.units["tsunade"], "1")
        self.assertTrue(all(not b.units[uid].shred_effects for uid in ("0", "1", "2")))

    def test_ultimate_boost_applies_after_hit_and_expires(self):
        b = self.battle()
        actor = b.units["tsunade"]
        actor.energy = 100
        with patch.object(b.mechanic_rng, "randint", return_value=1):
            b.act("tsunade", "thrash")
        self.assertEqual(actor.energy, 0)
        self.assertEqual(actor.effective_attack, 38)
        self.assertEqual(actor.action_progress, __import__("fractions").Fraction(1, 5))
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 38)
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 30)

    def test_momentum_can_be_disabled_for_shadow_battles(self):
        from dataclasses import replace
        b = Battle([replace(tsunade_spec(), disabled_mechanics=("tsunade.momentum",))],
                   [enemy_spec("e", "E", Stats(1000, 20, 4, 4, 20))])
        b._basic(b.units["tsunade"], "e")
        self.assertEqual(b.units["tsunade"].action_progress, 0)


if __name__ == "__main__":
    unittest.main()
