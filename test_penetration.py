import unittest
from dataclasses import replace

from hpi_attribution import attribute_hpi, replay_damage
from two_tone import Battle, Stats, enemy_spec, lily_spec, soul_spec


class PenetrationTests(unittest.TestCase):
    def setUp(self):
        self.b = Battle([lily_spec(), soul_spec()], [
            enemy_spec("target", "Target", Stats(1000, 20, 20, 20, 20))])
        self.lily = self.b.units["lily"]
        self.lily.spec = replace(self.lily.spec, stats=replace(self.lily.spec.stats, attack=20))
        self.target = self.b.units["target"]

    def damage(self, attacker, kind):
        return self.b._apply_defense(attacker, self.target, 20, kind)[0]

    def test_magical_penetration_and_shred_use_original_defense(self):
        self.b.apply_shred("target", 25, 2, "soul", kind="magical")
        self.assertEqual(self.damage(self.lily, "magical"), 10)
        self.assertEqual(self.damage(self.b.units["soul"], "magical"), 5)
        self.assertEqual(self.damage(self.lily, "physical"), 0)
        self.assertEqual(self.target.effective_defenses, (20, 15))

    def test_general_and_specific_penetration(self):
        self.lily.spec = replace(self.lily.spec, penetration_percent=25,
                                 physical_penetration_percent=25,
                                 magical_penetration_percent=0)
        self.b.apply_shred("target", 25, 2, "soul")
        self.assertEqual(self.lily.spec.penetration(), (50, 25))
        self.assertEqual(self.damage(self.lily, "physical"), 15)
        self.assertEqual(self.damage(self.lily, "magical"), 10)
        self.assertEqual(self.damage(self.lily, "mixed"), 13)
        self.assertEqual(self.damage(self.lily, "true"), 20)

    def test_shred_attribution_replays_personal_penetration(self):
        self.b.apply_shred("target", 25, 2, "soul", kind="magical")
        self.b._attack(self.lily, ["target"], "magical", 4, mechanic_id="test",
                       distribution="full", trigger_follow_up=False)
        hit = [e for e in self.b.events if e["event_type"] == "health.damage"][-1]
        snapshot = hit["amount"]["hpi_replay"]
        self.assertEqual(replay_damage(snapshot), hit["amount"]["applied"])
        self.assertGreater(replay_damage(snapshot), replay_damage(snapshot, frozenset({"soul"})))
        report = attribute_hpi(self.b.events, {"lily", "soul"}, {"target"})
        self.assertGreater(report["hpi_by_actor"]["soul"], 0)

    def test_invalid_percentages(self):
        for percent in (-1, 0.5):
            with self.assertRaises(ValueError):
                replace(self.lily.spec, penetration_percent=percent)


if __name__ == "__main__":
    unittest.main()
