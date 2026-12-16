import unittest
from dataclasses import replace

from hpi_attribution import attribute_hpi
from two_tone import Battle, Stats, enemy_spec, soul_spec


def make_battle():
    attacker = replace(soul_spec(), character="test", stats=Stats(100, 100, 4, 4, 20))
    enemies = [enemy_spec(f"e{i}", f"Enemy {i}", Stats(1000, 20, 4, 4, 20))
               for i in range(3)]
    return Battle([attacker], enemies)


class EchoTests(unittest.TestCase):
    def test_combined_actual_loss_distributed_as_true_damage(self):
        battle = make_battle()
        battle._attack(battle.units["soul"], ["e0", "e1", "e2"], "true", 4,
                       mechanic_id="test.attack", distribution="full",
                       echo_percent=20, trigger_follow_up=False)
        echo = [e for e in battle.events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "mechanic.echo"]
        self.assertEqual([e["amount"]["applied"] for e in echo], [20, 20, 20])
        self.assertTrue(all(e["damage_type"] == "true" for e in echo))
        self.assertTrue(all(e["amount"]["source_hp_lost"] == 300 for e in echo))
        report = attribute_hpi(battle.events, ["soul"], ["e0", "e1", "e2"])
        self.assertEqual(report["enemy_hp_removed"], 360)
        self.assertEqual(report["hpi_by_actor"]["soul"], 360)
        with self.assertRaises(ValueError):
            battle.apply_echo("soul", [echo[0]["event_id"]], 20)

    def test_overkill_excluded_and_remainder_conserved(self):
        battle = make_battle()
        battle.units["e0"].current_hp = 5
        battle._attack(battle.units["soul"], ["e0", "e1", "e2"], "true", 4,
                       mechanic_id="test.attack", distribution="full",
                       echo_percent=20, trigger_follow_up=False)
        echo = [e for e in battle.events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "mechanic.echo"]
        self.assertEqual([e["target_id"] for e in echo], ["e1", "e2"])
        self.assertEqual([e["amount"]["applied"] for e in echo], [21, 20])
        self.assertEqual(echo[0]["amount"]["source_hp_lost"], 205)
        report = attribute_hpi(battle.events, ["soul"], ["e0", "e1", "e2"])
        self.assertEqual(report["enemy_hp_removed"], 246)

    def test_no_echo_without_a_source_and_no_living_targets(self):
        battle = make_battle()
        with self.assertRaises(ValueError):
            battle.apply_echo("soul", [], 20)
        with self.assertRaises(ValueError):
            battle.apply_echo("soul", [], -1)
        battle._attack(battle.units["soul"], ["e0", "e1", "e2"], "true", 40,
                       mechanic_id="test.attack", distribution="full",
                       echo_percent=20, trigger_follow_up=False)
        self.assertFalse(any(e["mechanic_id"] == "mechanic.echo" for e in battle.events))


if __name__ == "__main__":
    unittest.main()
