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

    def test_slow_start_gain_loss_and_bounds(self):
        b = self.battle()
        actor = b.units["tsunade"]
        with patch.object(b.mechanic_rng, "randint", return_value=1):
            for _ in range(7):
                b._slow_start(actor)
        self.assertEqual((actor.slow_start_stacks, actor.effective_speed), (5, 35))
        with patch.object(b.mechanic_rng, "randint", return_value=100):
            for _ in range(7):
                b._slow_start(actor)
        self.assertEqual((actor.slow_start_stacks, actor.effective_speed), (0, 10))

    def test_basic_stun_and_resources(self):
        b = self.battle()
        actor = b.units["tsunade"]
        old_sp = b.skill_points
        with patch.object(b.mechanic_rng, "randint", return_value=1):
            b._basic(actor, "1")
        self.assertEqual(b.units["1"].stunned_turns, 1)
        self.assertEqual(actor.slow_start_stacks, 1)
        self.assertEqual(b.skill_points, old_sp + 1)
        self.assertEqual(actor.energy, 50)

    def test_skill_full_blast_shreds_each_target_and_costs_sp(self):
        b = self.battle()
        old_sp = b.skill_points
        with patch.object(b.mechanic_rng, "randint", side_effect=[25, 100]) as roll:
            b._body_slam(b.units["tsunade"], "1")
        self.assertEqual(b.skill_points, old_sp - 1)
        for uid in ("0", "1", "2"):
            self.assertEqual(b.units[uid].effective_defenses, (9, 8))
            self.assertEqual(b.units[uid].shred_effects[0].remaining_turns, 2)
        self.assertEqual(roll.call_count, 2)
        self.assertEqual(b.units["tsunade"].slow_start_stacks, 0)

    def test_body_slam_failed_roll_shreds_nobody(self):
        b = self.battle()
        with patch.object(b.mechanic_rng, "randint", side_effect=[26, 1]):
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
        self.assertEqual(actor.slow_start_stacks, 1)
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 38)
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 30)

    def test_seeded_mechanics(self):
        def sample(seed):
            b = Phase1Battle([tsunade_spec()], [enemy_spec("e", "E", Stats(1000, 20, 4, 4, 20))], seed=seed)
            for _ in range(10):
                b._slow_start(b.units["tsunade"])
            return [e["amount"]["roll"] for e in b.events if e["event_type"] == "chance.rolled"]
        self.assertEqual(sample(1), sample(1))
        self.assertNotEqual(sample(1), sample(2))


if __name__ == "__main__":
    unittest.main()
