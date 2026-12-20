import unittest
from fractions import Fraction
from unittest.mock import patch
from dataclasses import replace

from rating_report import CHARACTER_FACTORIES
from rune_mixed_benchmark import configurations
from two_tone import Battle, Stats, enemy_spec, tsunade_spec


class TsunadeTests(unittest.TestCase):
    def battle(self):
        enemies = [enemy_spec(str(i), str(i), Stats(1000, 20, 12, 8, 20)) for i in range(3)]
        return Battle([tsunade_spec()], enemies)

    def test_stats_and_builds(self):
        self.assertEqual(CHARACTER_FACTORIES["tsunade"]().stats, Stats(150, 25, 5, 3, 5, 10))
        builds = [sets for _, wearer, sets in configurations() if wearer == "tsunade" and sets]
        self.assertTrue(any(len(set(sets)) == 1 for sets in builds))
        self.assertTrue(any(len(set(sets)) == 2 for sets in builds))

    def test_momentum_start_and_once_per_attack_action(self):
        b = self.battle()
        actor = b.units["tsunade"]
        self.assertEqual(actor.action_progress, Fraction(1, 4))
        b._basic(actor, "1")
        self.assertEqual(actor.action_progress, Fraction(9, 20))
        b._body_slam(actor, "1")
        self.assertEqual(actor.action_progress, Fraction(13, 20))
        actor.energy = 100
        b.act("tsunade", "thrash")
        self.assertEqual(actor.action_progress, Fraction(17, 20))

    def test_incoming_multi_hit_counts_attacker_once(self):
        b = self.battle()
        actor = b.units["tsunade"]
        b._attack(b.units["0"], ["tsunade", "tsunade"], "physical", 4,
                  mechanic_id="enemy.multi_hit", distribution="full")
        self.assertEqual(actor.action_progress, Fraction(7, 20))
        b._attack(b.units["1"], ["tsunade"], "physical", 4,
                  mechanic_id="enemy.basic_attack", distribution="full")
        self.assertEqual(actor.action_progress, Fraction(9, 20))

    def test_basic_stun_chance_and_resources(self):
        for roll, stunned in [(40, 1), (41, 0)]:
            with self.subTest(roll=roll):
                b = self.battle()
                actor = b.units["tsunade"]
                old_sp = b.skill_points
                with patch.object(b.mechanic_rng, "randint", return_value=roll):
                    b._basic(actor, "1")
                self.assertEqual(b.units["1"].stunned_turns, stunned)
                self.assertEqual(b.skill_points, old_sp + 1)
                self.assertEqual(actor.energy, 50)

    def test_body_slam_full_blast_and_shred_cap(self):
        b = self.battle()
        actor = b.units["tsunade"]
        old_sp = b.skill_points
        with patch.object(b.mechanic_rng, "randint", return_value=40) as roll:
            for _ in range(3):
                b._body_slam(actor, "1")
        self.assertEqual(roll.call_count, 3)
        self.assertEqual(b.skill_points, old_sp - 3)
        for uid in ("0", "1", "2"):
            self.assertEqual(b.units[uid].effective_defenses, (6, 8))
            self.assertEqual(len(b.units[uid].shred_effects), 2)
            self.assertTrue(all(e.remaining_turns == 2 for e in b.units[uid].shred_effects))

    def test_body_slam_failed_roll(self):
        b = self.battle()
        with patch.object(b.mechanic_rng, "randint", return_value=41):
            b._body_slam(b.units["tsunade"], "1")
        self.assertTrue(all(not b.units[uid].shred_effects for uid in ("0", "1", "2")))

    def test_body_slam_refreshes_only_matching_stacks_at_cap(self):
        b = self.battle()
        actor = b.units["tsunade"]
        with patch.object(b.mechanic_rng, "randint", return_value=40):
            b._body_slam(actor, "1")
            target = b.units["1"]
            target.shred_effects[0].remaining_turns = 1
            b._body_slam(actor, "1")
            self.assertEqual([e.remaining_turns for e in target.shred_effects], [1, 2])
            other = b.apply_shred("1", 10, 3, "other", kind="physical")
            b._body_slam(actor, "1")
        self.assertEqual([e.remaining_turns for e in target.shred_effects], [2, 2, 3])
        self.assertEqual(target.shred_effects[-1].instance_id, other)
        self.assertEqual(sum(e["event_type"] == "status.refreshed" and
                             e["mechanic_id"] == "tsunade.body_slam.shred" and
                             e["target_id"] == "1" for e in b.events), 2)

    def test_ultimate_boost_caps_and_expires(self):
        b = self.battle()
        actor = b.units["tsunade"]
        with patch.object(b.mechanic_rng, "randint", return_value=40):
            for _ in range(3):
                actor.energy = 100
                b.act("tsunade", "thrash")
        self.assertEqual(actor.energy, 0)
        self.assertEqual(actor.effective_attack, 35)
        self.assertEqual(len(actor.timed_attack_boosts), 2)
        b.turn_counter += 1
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 35)
        b.turn_counter += 1
        b._tick_timed_attack_boosts(actor)
        self.assertEqual(actor.effective_attack, 25)

    def test_thrashing_at_cap_refreshes_both_boosts(self):
        b = self.battle()
        actor = b.units["tsunade"]
        with patch.object(b.mechanic_rng, "randint", return_value=40):
            for _ in range(2):
                actor.energy = 100
                b.act("tsunade", "thrash")
            actor.timed_attack_boosts[0].remaining_turns = 1
            actor.energy = 100
            b.act("tsunade", "thrash")
        self.assertEqual([s.remaining_turns for s in actor.timed_attack_boosts], [2, 2])
        self.assertEqual(actor.effective_attack, 35)

    def test_momentum_can_be_disabled_for_shadow_battles(self):
        b = Battle([replace(tsunade_spec(), disabled_mechanics=("tsunade.momentum",))],
                   [enemy_spec("e", "E", Stats(1000, 20, 4, 4, 20))])
        b._basic(b.units["tsunade"], "e")
        self.assertEqual(b.units["tsunade"].action_progress, 0)


if __name__ == "__main__":
    unittest.main()
