import unittest
from dataclasses import replace

from two_tone import Battle, Stats, dawn_spec, dylan_spec, enemy_spec


class ShredTests(unittest.TestCase):
    def battle(self):
        dylan = dylan_spec()
        dylan = replace(dylan, stats=replace(dylan.stats, attack=20, critical_chance=0))
        return Battle([dawn_spec(), dylan], [
            enemy_spec("target", "Target", Stats(1000, 20, 10, 6, 20))])

    def test_types_stack_and_expire_independently(self):
        b = self.battle()
        target = b.units["target"]
        b.apply_shred("target", 50, 1, "dawn", kind="physical")
        b.apply_shred("target", 50, 2, "dylan", kind="magical")
        self.assertEqual(target.effective_defenses, (5, 3))
        b.apply_shred("target", 25, 2, "dawn")
        self.assertEqual(target.effective_defenses, (3, 2))
        b._tick_marks(target)
        self.assertEqual(target.effective_defenses, (8, 2))
        b._tick_marks(target)
        self.assertEqual(target.effective_defenses, (10, 6))
        self.assertFalse(target.shred_effects)

    def test_damage_types_and_ignore(self):
        b = self.battle()
        target, attacker = b.units["target"], b.units["dylan"]
        b.apply_shred("target", 50, 2, "dylan", kind="physical")
        expected = {"physical": 23, "magical": 21, "mixed": 22, "true": 30}
        for kind, damage in expected.items():
            with self.subTest(kind=kind):
                self.assertEqual(b._apply_defense(attacker, target, 30, kind)[0], damage)
        from two_tone import defense_factor_for
        self.assertEqual(defense_factor_for(20, 5, 6, "physical", 50).numerator, 7)

    def test_shred_increases_physical_damage(self):
        b = self.battle()
        baseline = b._apply_defense(b.units["dylan"], b.units["target"], 20, "physical")[0]
        b.apply_shred("target", 50, 2, "dawn", kind="physical")
        b._attack(b.units["dylan"], ["target"], "physical", 4,
                  mechanic_id="test.attack", distribution="full", trigger_follow_up=False)
        hit = [e for e in b.events if e["event_type"] == "health.damage"][-1]
        self.assertEqual(hit["amount"]["applied"], 15)
        self.assertGreater(hit["amount"]["applied"], baseline)
        self.assertEqual(b.units["target"].shred_effects[0].source_id, "dawn")

    def test_cached_defense_matches_exact_factor(self):
        from two_tone import _damage_after_defense, defense_factor_for, round_ratio
        for attack in (1, 20, 75):
            for physical, magical in ((0, 0), (4, 9), (-12, 30), (100, -5)):
                for kind in ("physical", "magical", "mixed", "mixed_true", "true"):
                    for ignore in (0, 25, 100):
                        factor = defense_factor_for(attack, physical, magical, kind, ignore)
                        for raw in (0, 1, 17, 83):
                            expected = round_ratio(raw * factor.numerator, factor.denominator)
                            self.assertEqual(
                                _damage_after_defense(raw, attack, physical, magical, kind, ignore),
                                (expected, factor))

    def test_invalid_shred(self):
        b = self.battle()
        for percent, turns, kind in ((0, 1, "both"), (10, 0, "both"),
                                     (10, 1, "unknown"), (-1.5, 1, "both")):
            with self.assertRaises(ValueError):
                b.apply_shred("target", percent, turns, "dawn", kind=kind)
