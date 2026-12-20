import unittest
from dataclasses import replace
from fractions import Fraction

from content_tags import active_rune_sets, rune_compatibility
from rune_synergy import affinity_links, validate_allocation_rules
from runes import Rune, equip_runes
from two_tone import Battle, Stats, enemy_spec, soul_spec


class SharpnessTests(unittest.TestCase):
    def battle(self, pieces, chance=10, disabled=False):
        unit = soul_spec()
        unit = replace(unit, stats=replace(unit.stats, critical_chance=chance),
                       disabled_mechanics=("rune.sharpness",) if disabled else ())
        rune = Rune("sharpness", ("hp", "attack", "speed"))
        unit = equip_runes(unit, [rune] * pieces).unit
        enemy = enemy_spec("e", "Enemy", Stats(1000, 20, 4, 4, 20))
        return Battle([unit], [enemy])

    def test_set_strength_and_relative_scaling(self):
        for pieces, chance, multiplier in (
            (1, 10, Fraction(3, 2)),
            (2, 12.5, Fraction(15, 8)),
            (3, 12.5, Fraction(15, 8)),
            (4, 15, Fraction(9, 4)),
        ):
            with self.subTest(pieces=pieces):
                battle = self.battle(pieces)
                self.assertEqual(battle.units["soul"].spec.stats.critical_chance, chance)
                self.assertEqual(battle._critical_multiplier("soul"), multiplier)

    def test_zero_chance_and_disabled_mechanic(self):
        self.assertEqual(self.battle(4, 0).units["soul"].spec.stats.critical_chance, 0)
        battle = self.battle(4, disabled=True)
        self.assertEqual(battle.units["soul"].spec.stats.critical_chance, 10)
        self.assertEqual(battle._critical_multiplier("soul"), Fraction(3, 2))

    def test_damage_and_event_multiplier(self):
        battle = self.battle(4, 100)
        self.assertEqual(battle._critical_damage("soul", 80), (180, True))
        battle._fixed_hp_damage(battle.units["e"], 80, "soul", "status.bleed")
        hit = next(e for e in battle.events if e["event_type"] == "health.damage")
        self.assertEqual(hit["amount"]["critical_multiplier"], "2.25")
        self.assertEqual(hit["amount"]["applied"], 180)

    def test_passive_compatibility_and_synergy(self):
        self.assertEqual(active_rune_sets(["sharpness"] * 2), {"sharpness": 50})
        self.assertEqual(rune_compatibility("soul", ["sharpness"] * 4), {"sharpness": 100})
        self.assertTrue(affinity_links("soul", ("soul",), "sharpness"))
        validate_allocation_rules()
