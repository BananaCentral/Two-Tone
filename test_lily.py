import unittest
from fractions import Fraction
from dataclasses import replace

from hpi_attribution import attribute_hpi
from two_tone import Battle, Stats, dawn_spec, enemy_spec, lily_spec, soul_spec


class LilyTests(unittest.TestCase):
    def battle(self):
        enemies = [enemy_spec(f"e{i}", "Enemy", Stats(1000, 20, 12, 20, 20))
                   for i in range(3)]
        battle = Battle([lily_spec(), soul_spec()], enemies)
        battle.units["soul"].follow_up_charges = 0
        return battle

    def test_base_stats_and_magical_ignore_before_shred(self):
        b = self.battle()
        lily, enemy = b.units["lily"], b.units["e0"]
        self.assertEqual(lily.spec.stats, Stats(100, 15, 3, 5, 25))
        self.assertEqual(b._apply_defense(lily, enemy, 15, "magical")[0], 0)
        b.apply_shred("e0", 25, 2, "soul", kind="magical")
        # 20 base - 5 passive ignore - 5 Shred = 10 effective Defense.
        self.assertEqual(b._apply_defense(lily, enemy, 15, "magical")[0], 5)
        self.assertEqual(b._apply_defense(b.units["soul"], enemy, 20, "magical")[0], 5)
        self.assertEqual(b._apply_defense(lily, enemy, 15, "physical")[0], 3)
        b._attack(lily, ["e0"], "magical", 4, mechanic_id="test.hit",
                  distribution="full", trigger_follow_up=False)
        report = attribute_hpi(b.events, {"lily", "soul"}, {"e0", "e1", "e2"})
        self.assertGreater(report["hpi_by_actor"]["soul"], 0)
        self.assertEqual(sum(report["hpi_by_actor"].values()), report["enemy_hp_removed"])

    def test_skill_applies_shred_after_damage_and_expires(self):
        b = self.battle()
        b._arcane_acid(b.units["lily"])
        for uid in ("e0", "e1", "e2"):
            self.assertEqual(b.units[uid].effective_defenses, (12, 15))
            self.assertEqual(b.units[uid].shred_effects[0].remaining_turns, 2)
        events = [e for e in b.events if e["event_type"] == "health.damage"]
        self.assertTrue(all(e["amount"]["applied"] == 0 for e in events))
        self.assertEqual(b.units["lily"].energy, 60)
        b._tick_marks(b.units["e0"])
        b._tick_marks(b.units["e0"])
        self.assertEqual(b.units["e0"].effective_defenses, (12, 20))

    def test_ultimate_buff_after_hit_and_expires(self):
        b = self.battle()
        lily = b.units["lily"]
        lily.energy = 100
        b.act("lily", "primordial_energy")
        hits = [e for e in b.events if e["event_type"] == "health.damage"]
        self.assertEqual(len(hits), 3)
        self.assertTrue(all(e["amount"]["amplification_percent"] == 0 for e in hits))
        self.assertEqual(lily.magical_amplification_turns, 2)
        b._basic(lily, None)
        hits = [e for e in b.events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "lily.basic_attack"]
        self.assertTrue(all(e["amount"]["amplification_percent"] == 25 for e in hits))
        b._tick_lily_amplification(lily)
        b._tick_lily_amplification(lily)
        self.assertEqual(lily.magical_amplification_turns, 0)
        attribute_hpi(b.events, {"lily", "soul"}, {"e0", "e1", "e2"})

    def test_passive_ablation(self):
        b = self.battle()
        lily = b.units["lily"]
        lily.spec = replace(lily.spec, stats=replace(lily.spec.stats, attack=30))
        self.assertEqual(b._apply_defense(lily, b.units["e0"], 30, "magical")[0], 15)
        lily.spec = replace(lily.spec, disabled_mechanics=("lily.diminishing_light",))
        self.assertEqual(b._apply_defense(lily, b.units["e0"], 30, "magical")[0], 10)

    def test_ultimate_buffs_next_magical_attack_per_ally(self):
        b = Battle([lily_spec(), dawn_spec()], [
            enemy_spec(f"e{i}", "Enemy", Stats(1000, 20, 0, 0, 20)) for i in range(2)])
        b.units["lily"].energy = 100
        b.act("lily", "primordial_energy")
        ally = b.units["dawn"]
        self.assertEqual(len(ally.next_magical_amplification_sources), 1)
        b._attack(ally, ["e0"], "physical", 4, mechanic_id="test.physical",
                  distribution="full", trigger_follow_up=False)
        self.assertEqual(len(ally.next_magical_amplification_sources), 1)
        b._attack(ally, ["e0", "e1"], "magical", 4, mechanic_id="test.magic",
                  distribution="full", trigger_follow_up=False)
        hits = [e for e in b.events if e["mechanic_id"] == "test.magic"
                and e["event_type"] == "health.damage"]
        self.assertEqual([e["amount"]["amplification_percent"] for e in hits], [25, 25])
        self.assertFalse(ally.next_magical_amplification_sources)
        b._attack(ally, ["e0"], "magical", 4, mechanic_id="test.next",
                  distribution="full", trigger_follow_up=False)
        hit = [e for e in b.events if e["mechanic_id"] == "test.next"
               and e["event_type"] == "health.damage"][-1]
        self.assertEqual(hit["amount"]["amplification_percent"], 0)
        report = attribute_hpi(b.events, {"lily", "dawn"}, {"e0", "e1"})
        self.assertGreater(report["hpi_by_actor"]["lily"], 0)


if __name__ == "__main__":
    unittest.main()
