import unittest
from dataclasses import replace

from enemy_controller import Phase1Battle
from runes import Rune, equip_runes
from two_tone import Battle, Stats, enemy_spec, soul_spec, round_percent, roll_percent


def with_chance(spec, chance):
    return replace(spec, stats=replace(spec.stats, critical_chance=chance))


def battle(chance):
    return Battle([with_chance(soul_spec(), chance)],
                  [enemy_spec("e1", "E1", Stats(1000, 20, 4, 4, 20)),
                   enemy_spec("e2", "E2", Stats(1000, 20, 4, 4, 20))])


def hits(b):
    return [e for e in b.events if e["event_type"] == "health.damage"]


class CriticalTests(unittest.TestCase):
    def test_base_and_rune_allocation(self):
        self.assertEqual(soul_spec().stats.critical_chance, 10)
        rune = Rune("amplify", ("critical_chance", "attack", "speed"))
        equipped = equip_runes(soul_spec(), [rune] * 4)
        self.assertEqual(rune.bonuses()["critical_chance"], 2.5)
        self.assertEqual(equipped.unit.stats.critical_chance, 20)

    def test_final_damage_before_shield_and_per_target_roll(self):
        b = battle(100)
        b.grant_shield("e1", 10, "e1")
        b._attack(b.units["soul"], ["e1", "e2"], "true", 4,
                  mechanic_id="test.attack", distribution="full", trigger_follow_up=False)
        self.assertEqual([e["amount"]["final_before_hp_cap"] for e in hits(b)], [30, 30])
        self.assertEqual([e["amount"]["applied"] for e in hits(b)], [20, 30])
        self.assertTrue(all(e["amount"]["critical"] for e in hits(b)))
        b = battle(0)
        b._attack(b.units["soul"], ["e1"], "true", 4,
                  mechanic_id="test.attack", distribution="full", trigger_follow_up=False)
        self.assertEqual(hits(b)[0]["amount"]["applied"], 20)
        self.assertFalse(hits(b)[0]["amount"]["critical"])

    def test_dot_can_crit_but_reflect_and_recoil_do_not_reroll(self):
        b = battle(100)
        b._fixed_hp_damage(b.units["e1"], 10, "soul", "status.bleed")
        b._fixed_hp_damage(b.units["e1"], 10, "soul", "mechanic.reflect", reaction=True)
        b._fixed_hp_damage(b.units["soul"], 10, "soul", "toll.recoil")
        self.assertEqual([e["amount"]["applied"] for e in hits(b)], [15, 10, 10])
        self.assertEqual([e["amount"]["critical"] for e in hits(b)], [True, False, False])

    def test_seeded_critical_rolls_are_reproducible(self):
        results = []
        for seed in (7, 7, 8):
            b = Phase1Battle([soul_spec()], [enemy_spec("e", "E", Stats(1000, 20, 4, 4, 20))],
                             seed=seed)
            results.append([b._critical_damage("soul", 20)[1] for _ in range(100)])
        self.assertEqual(results[0], results[1])
        self.assertNotEqual(results[0], results[2])

    def test_chance_rounds_and_rolls_in_quarter_points(self):
        self.assertEqual(battle(10.13).units["soul"].spec.stats.critical_chance, 10.25)
        self.assertEqual(battle(10.12).units["soul"].spec.stats.critical_chance, 10)
        b = battle(0.25)
        class Roll:
            def randint(self, low, high):
                self.bounds = (low, high)
                return 1
        b.critical_rng = Roll()
        self.assertEqual(b._critical_damage("soul", 20), (30, True))
        self.assertEqual(b.critical_rng.bounds, (1, 400))

    def test_percentage_precision(self):
        self.assertEqual(round_percent(12.12), 12)
        self.assertEqual(round_percent(12.125), 12.25)
        b = battle(10)
        b.apply_reflect("soul", 12.62, 2, "soul")
        self.assertEqual(b.units["soul"].reflect_effects[0].percent, 12.5)
        b.apply_shred("e1", 12.88, 2, "soul")
        self.assertEqual(b.units["e1"].shred_effects[0].percent, 13)
        class Roll:
            def randint(self, low, high):
                return 49
        self.assertEqual(roll_percent(Roll(), 12.25), (12.25, True))

    def test_chance_above_100_is_certain(self):
        b = battle(120)
        self.assertEqual(b._critical_damage("soul", 20), (30, True))


if __name__ == "__main__":
    unittest.main()
