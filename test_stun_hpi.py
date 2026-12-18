import unittest
from dataclasses import replace

from delay_attribution import stun_gates, stun_sources
from hpi_attribution import attribute_hpi
from test_delay_attribution import event
from two_tone import Battle, Stats, enemy_spec, soul_spec, tsunade_spec


class StunHpiTests(unittest.TestCase):
    def test_skipped_lethal_action_credits_stun_source(self):
        applied = event("s", "status.applied", "tsunade", "enemy", 1, "status.stun")
        tick = event("t", "status.ticked", "enemy", "enemy", 2, "status.stun")
        tick["effect_instance_id"] = "s"
        baseline = [applied, tick, event("a", "action.resolved", "soul", None, 3)]
        shadow = [event("x", "action.resolved", "enemy", None, 2, "enemy.basic"),
                  event("y", "health.damage", "enemy", "soul", 2, "enemy.basic",
                        ("x",), change={"before": 20, "after": 0})]
        self.assertEqual(stun_sources(baseline, {"tsunade", "soul"}, {"enemy"}), {"tsunade"})
        self.assertEqual(stun_gates(baseline, shadow, "tsunade", {"tsunade", "soul"}, {"enemy"}),
                         {"a": {"tsunade"}})
        shadow[1]["state_change"]["after"] = 1
        self.assertFalse(stun_gates(baseline, shadow, "tsunade", {"tsunade", "soul"}, {"enemy"}))

    def test_unconsumed_stun_has_no_gate(self):
        applied = event("s", "status.applied", "tsunade", "enemy", 1, "status.stun")
        self.assertFalse(stun_sources([applied], {"tsunade"}, {"enemy"}))

    def test_shadow_can_disable_only_one_sources_stun(self):
        enemy = enemy_spec("enemy", "Enemy", Stats(1000, 20, 12, 8, 20))
        tsunade = replace(tsunade_spec(), disabled_mechanics=("status.stun",))
        b = Battle([tsunade, soul_spec()], [enemy])
        b.apply_stun("enemy", 1, "tsunade")
        self.assertEqual(b.units["enemy"].stunned_turns, 0)
        b.apply_stun("enemy", 1, "soul")
        self.assertEqual(b.units["enemy"].stunned_turns, 1)

    def test_physical_shred_credits_source_for_extra_ally_damage(self):
        enemy = enemy_spec("enemy", "Enemy", Stats(1000, 20, 12, 8, 20))
        b = Battle([tsunade_spec(), soul_spec()], [enemy])
        b.apply_shred("enemy", 25, 2, "tsunade", kind="physical")
        b._attack(b.units["tsunade"], ["enemy"], "physical", 4,
                  mechanic_id="test.physical", distribution="full", trigger_follow_up=False)
        report = attribute_hpi(b.events, {"tsunade", "soul"}, {"enemy"})
        self.assertEqual(report["hpi_by_actor"]["tsunade"], report["enemy_hp_removed"])
        # A different ally's physical hit transfers only the extra damage.
        b = Battle([tsunade_spec(), soul_spec()], [enemy])
        b.apply_shred("enemy", 25, 2, "tsunade", kind="physical")
        b._attack(b.units["soul"], ["enemy"], "physical", 4,
                  mechanic_id="test.physical", distribution="full", trigger_follow_up=False)
        report = attribute_hpi(b.events, {"tsunade", "soul"}, {"enemy"})
        self.assertGreater(report["hpi_by_actor"]["tsunade"], 0)
        self.assertEqual(sum(report["hpi_by_actor"].values()), report["enemy_hp_removed"])


if __name__ == "__main__":
    unittest.main()
