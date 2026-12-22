import unittest
from dataclasses import replace

from two_tone import Battle, Stats, dawn_spec, enemy_spec, luna_spec


class RicochetTests(unittest.TestCase):
    def test_ally_attack_spreads_damage_including_original_targets(self):
        luna = luna_spec()
        dawn = replace(dawn_spec(), stats=Stats(100, 30, 2, 6, 30, 0))
        b = Battle([luna, dawn], [
            enemy_spec(str(i), str(i), Stats(1000, 20, 0, 0, 20, 0)) for i in range(3)])
        for uid in ("0", "1", "2"):
            b._apply_ricochet_mark(b.units["luna"], b.units[uid], "test")
        b._attack(b.units["dawn"], ["0", "1", "2"], "true", 4,
                  mechanic_id="test.ally", distribution="full")
        hits = [e["amount"]["applied"] for e in b.events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "luna.ricochet"]
        self.assertEqual(hits, [9, 9, 9])

    def test_luna_triggers_existing_but_not_new_marks(self):
        b = Battle([luna_spec()], [enemy_spec("e", "Enemy", Stats(1000, 20, 0, 0, 20, 0))])
        b._attack(b.units["luna"], ["e"], "true", 4, mechanic_id="test.first", distribution="full")
        def hits():
            return [e["amount"]["applied"] for e in b.events
                    if e["mechanic_id"] == "luna.ricochet" and e["event_type"] == "health.damage"]
        self.assertEqual(hits(), [])
        b._attack(b.units["luna"], ["e"], "true", 4, mechanic_id="test.self", distribution="full")
        self.assertEqual(hits(), [2])


if __name__ == "__main__":
    unittest.main()
