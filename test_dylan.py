import unittest
from fractions import Fraction

from two_tone import Battle, Stats, dylan_spec, enemy_spec


class NoCriticalRoll:
    def randint(self, low, high):
        return high


class DylanTests(unittest.TestCase):
    def battle(self):
        b = Battle([dylan_spec()], [
            enemy_spec("e1", "Enemy 1", Stats(1000, 20, 0, 0, 20, 0)),
            enemy_spec("e2", "Enemy 2", Stats(1000, 20, 0, 0, 20, 0))])
        b.critical_rng = NoCriticalRoll()
        return b

    def strike(self, b, target):
        b.units["dylan"].action_progress = 1
        self.assertTrue(b.start_turn("dylan"))
        b.act("dylan", "first_strike", target)

    def test_stats_and_first_strike_mark(self):
        b = self.battle()
        self.assertEqual(b.units["dylan"].spec.stats, Stats(50, 35, 2, 2, 35, 10))
        self.strike(b, "e1")
        target = b.units["e1"]
        self.assertEqual(target.current_hp, 930)
        self.assertEqual(target.marks["lethality"], 2)
        b._tick_marks(target)
        self.strike(b, "e1")
        self.assertEqual(target.current_hp, 895)
        self.assertEqual(target.marks["lethality"], 1)

    def test_execute_and_ambush_advance(self):
        b = self.battle()
        self.strike(b, "e1")
        b.units["e1"].current_hp = 100
        self.strike(b, "e1")
        self.assertTrue(b.units["e1"].removed)
        dylan = b.units["dylan"]
        dylan.energy = 100
        dylan.action_progress = Fraction(0)
        b.act("dylan", "ambush")
        self.assertEqual(dylan.action_progress, 1)
        self.assertEqual(dylan.energy, 0)


if __name__ == "__main__":
    unittest.main()
