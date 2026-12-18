import unittest

from rating_report import CHARACTER_FACTORIES
from runes import equip_runes
from utility_benchmark import SETS, benchmark_runes


class BenchmarkLoadoutTests(unittest.TestCase):
    def test_teammates_keep_active_standard_sets(self):
        for unit_id, factory in CHARACTER_FACTORIES.items():
            if unit_id == "soul":
                continue
            runes = benchmark_runes(unit_id, "soul", ("amplify",) * 4, 3)
            equipped = equip_runes(factory(), runes)
            self.assertEqual(len(runes), 4)
            self.assertEqual(equipped.unit.rune_set_strengths, ((SETS[unit_id], 100),))

    def test_wearer_can_test_half_strength_without_extra_sets(self):
        runes = benchmark_runes("soul", "soul", ("amplify",) * 2, 0)
        unit = equip_runes(CHARACTER_FACTORIES["soul"](), runes).unit
        self.assertEqual(unit.rune_set_strengths, (("amplify", 50),))
        self.assertEqual(len(runes), 4)

    def test_standard_control_equips_every_teammate(self):
        for unit_id in CHARACTER_FACTORIES:
            runes = benchmark_runes(unit_id, "none", (), 1)
            unit = equip_runes(CHARACTER_FACTORIES[unit_id](), runes).unit
            self.assertEqual(unit.rune_set_strengths, ((SETS[unit_id], 100),))


if __name__ == "__main__":
    unittest.main()
