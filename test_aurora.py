import unittest
import random
from fractions import Fraction

from enemy_controller import Phase1Battle
from rating_report import CHARACTER_FACTORIES
from rating_runner import _weighted_action
from two_tone import aurora_spec, soul_spec, enemy_spec, Stats, defense_factor_for


def battle():
    enemies = [enemy_spec(f"e{i}", f"Enemy {i}", Stats(200, 20, 4, 4, 20)) for i in range(3)]
    return Phase1Battle([aurora_spec(), soul_spec()], enemies)


def turn(b, uid, action, target=None):
    b.units[uid].action_progress = 1
    if b.start_turn(uid):
        b.act(uid, action, target)


class AuroraTests(unittest.TestCase):
    def test_glow_cannot_crit(self):
        from dataclasses import replace
        b = battle()
        a = b.units["aurora"]
        a.spec = replace(a.spec, stats=replace(a.spec.stats, critical_chance=100))
        turn(b, "aurora", "radiant_glow")
        b.units["e0"].action_progress = 1
        self.assertTrue(b.start_turn("e0"))
        hit = next(e for e in b.events if e["event_type"] == "health.damage"
                   and e["mechanic_id"] == "aurora.radiant_glow")
        self.assertFalse(hit["amount"]["critical"])
        self.assertEqual(hit["amount"]["applied"], 2)
        b.end_turn()

    def test_stats_and_true_damage(self):
        b = battle()
        self.assertEqual(CHARACTER_FACTORIES["aurora"]().stats, Stats(100, 20, 5, 5, 30, 0))
        self.assertEqual(defense_factor_for(10, 4, 4, "true"), Fraction(1))
        turn(b, "aurora", "basic")
        hits = [e for e in b.events if e["event_type"] == "health.damage" and
                e["mechanic_id"] == "aurora.basic_attack"]
        self.assertEqual(len(hits), 3)
        self.assertTrue(all(e["damage_type"] == "true" for e in hits))

    def test_veil_and_recharge(self):
        b = battle()
        a = b.units["aurora"]
        self.assertEqual(a.spec.ultimate_cost, 110)
        b.skill_points = 0
        for remaining in (2, 1, 0):
            turn(b, "aurora", "radiant_glow")
            self.assertEqual(a.cosmic_veil_stacks, remaining)
            self.assertEqual(b.skill_points, 0)
        a.action_progress = 1
        self.assertTrue(b.start_turn("aurora"))
        with self.assertRaises(ValueError):
            b.act("aurora", "radiant_glow")
        b.act("aurora", "basic")
        a.energy = 110
        b.act("aurora", "prismatic_field")
        self.assertEqual(a.cosmic_veil_stacks, 3)
        self.assertEqual(a.energy, 0)

    def test_glow_ticks_refreshes_and_transfers(self):
        b = battle()
        a = b.units["aurora"]
        a.cosmic_veil_stacks = 100
        for _ in range(10):
            turn(b, "aurora", "radiant_glow")
        e = b.units["e0"]
        self.assertEqual(e.radiant_glow["aurora"]["stacks"], 10)
        e.action_progress = 1
        self.assertTrue(b.start_turn("e0"))
        self.assertEqual(e.current_hp, 180)
        b.end_turn()
        self.assertEqual(e.radiant_glow["aurora"]["remaining_turns"], 1)
        turn(b, "aurora", "radiant_glow")
        self.assertEqual(e.radiant_glow["aurora"]["remaining_turns"], 2)
        # Remove the receiving enemy's own stacks to isolate the transfer.
        b.units["e1"].radiant_glow.clear()
        e.current_hp = 1
        b._fixed_hp_damage(e, 1, "soul", "test.damage")
        self.assertEqual(b.units["e1"].radiant_glow["aurora"]["stacks"], 5)
        self.assertFalse(e.radiant_glow)

    def test_field_buff_triggers_once_per_ally_attack_and_expires(self):
        b = battle()
        a = b.units["aurora"]
        a.energy = 110
        b.act("aurora", "prismatic_field")
        self.assertEqual(a.action_progress, Fraction(1, 4))
        self.assertEqual(b.units["soul"].effective_attack, 25)
        self.assertEqual(a.effective_attack, 25)
        b._attack(b.units["soul"], ["e0", "e1"], "true", 1,
                  mechanic_id="test.ally_attack", distribution="full", trigger_follow_up=False)
        self.assertEqual(a.action_progress, Fraction(1, 2))
        b._attack(a, ["e0"], "true", 1, mechanic_id="test.self_attack",
                  distribution="full", trigger_follow_up=False)
        self.assertEqual(a.action_progress, Fraction(1, 2))
        for _ in range(3):
            turn(b, "aurora", "basic")
        self.assertEqual(a.prismatic_field_turns, 0)
        self.assertEqual(b.units["soul"].effective_attack, 20)

    def test_field_ends_when_aurora_is_downed(self):
        b = battle()
        a = b.units["aurora"]
        a.energy = 110
        b.act("aurora", "prismatic_field")
        b._fixed_hp_damage(a, 1000, "e0", "test.damage")
        self.assertEqual(a.prismatic_field_turns, 0)
        self.assertEqual(b.units["soul"].effective_attack, 20)

    def test_free_skill_triggers_eternal_sun_and_recycle(self):
        from dataclasses import replace
        unit = replace(aurora_spec(), rune_set_strengths=(("eternal_sun", 100), ("recycle", 100)))
        b = Phase1Battle([unit], [enemy_spec("e", "Enemy", Stats(200, 20, 4, 4, 20))])
        b.skill_points = 0
        before = b.units["aurora"].energy
        turn(b, "aurora", "radiant_glow")
        self.assertEqual(b.skill_points, 2)
        self.assertEqual(b.units["aurora"].energy, before + 30)
        self.assertGreater(b.rune_state("aurora")["eternal_sun"]["cooldown"], 0)

    def test_skill_available_without_sp(self):
        b = battle()
        b.skill_points = 0
        b.units["aurora"].action_progress = 1
        self.assertTrue(b.start_turn("aurora"))
        self.assertIn("radiant_glow", [a["action"] for a in b.available_actions("aurora")])
        b.action_rng = random.Random(0)
        self.assertIn(_weighted_action(b, "aurora", {"basic": 0, "skill": 100}), {"skill"})
        b.act("aurora", "radiant_glow")


if __name__ == "__main__":
    unittest.main()
