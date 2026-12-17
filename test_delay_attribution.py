import unittest
from fractions import Fraction

from delay_attribution import delay_gates, delay_sources
from hpi_attribution import attribute_hpi
from rating_runner import run_weighted_battle
from two_tone import Battle, Stats, enemy_spec, soul_spec, luna_spec
from utility_benchmark import equipped_team


def event(eid, kind, actor, target, time, mechanic="test", causes=(), amount=None, change=None):
    return {"event_id": eid, "event_type": kind, "actor_id": actor, "target_id": target,
            "elapsed_cycles_exact": str(time), "mechanic_id": mechanic,
            "caused_by": list(causes), "amount": amount or {}, "state_change": change or {}}


class DelayAttributionTests(unittest.TestCase):
    def traces(self):
        baseline = [
            event("d", "turn.progress_changed", "luna", "enemy", 1, "rune.dark_matter",
                  amount={"action_delay_percent": 100}),
            event("a", "action.resolved", "soul", None, 3),
            event("b", "action.resolved", "enemy", None, 4, "enemy.basic"),
        ]
        shadow = [
            event("x", "action.resolved", "enemy", None, 2, "enemy.basic"),
            event("y", "health.damage", "enemy", "soul", 2, "enemy.basic", ("x",),
                  change={"before": 20, "after": 0}),
        ]
        return baseline, shadow

    def test_earlier_lethal_enemy_action_gates_observed_action(self):
        baseline, shadow = self.traces()
        self.assertEqual(delay_sources(baseline, {"enemy"}), {"luna"})
        self.assertEqual(delay_gates(baseline, shadow, "luna", {"soul", "luna"}, {"enemy"}),
                         {"a": {"luna"}})

    def test_nonlethal_or_unmatched_action_does_not_credit(self):
        baseline, shadow = self.traces()
        shadow[1]["state_change"]["after"] = 1
        self.assertFalse(delay_gates(baseline, shadow, "luna", {"soul"}, {"enemy"}))
        shadow[1]["state_change"]["after"] = 0
        baseline[-1]["mechanic_id"] = "enemy.special"
        self.assertFalse(delay_gates(baseline, shadow, "luna", {"soul"}, {"enemy"}))

    def test_revival_ends_credit_interval(self):
        baseline, shadow = self.traces()
        shadow.append(event("z", "health.revive_restore", "luna", "soul", 3))
        self.assertFalse(delay_gates(baseline, shadow, "luna", {"soul"}, {"enemy"}))

    def test_credit_transfers_without_double_counting(self):
        battle = Battle([soul_spec(), luna_spec()],
                        [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        battle.units["soul"].action_progress = Fraction(1)
        battle.start_turn("soul")
        battle.act("soul", "basic", "enemy")
        action = next(e for e in battle.events if e["event_type"] == "action.resolved")
        report = attribute_hpi(battle.events, {"soul", "luna"}, {"enemy"},
                               delay_action_gates={action["event_id"]: {"luna"}})
        self.assertEqual(report["enabled_by_actor"]["luna"], 15)
        self.assertEqual(report["direct_by_actor"]["soul"], 0)
        self.assertEqual(sum(report["hpi_by_actor"].values()), report["enemy_hp_removed"])

    def test_paired_replay_in_a_real_battle(self):
        row = run_weighted_battle(equipped_team(("dawn", "dylan", "logan", "luna"), 1),
                                  ["bear", "monkey", "goblin"], "skill_focused",
                                  seed=1, include_events=True)
        self.assertTrue(any(e["mechanic_id"] == "rune.dark_matter"
                            and e["event_type"] == "turn.progress_changed"
                            for e in row["events"]))
        self.assertTrue(all(sources == ["luna"] for sources in row["delay_action_gates"].values()))
        hpi = row["hpi_attribution"]
        self.assertEqual(sum(hpi["hpi_by_actor"].values()) + hpi["unassigned"],
                         hpi["enemy_hp_removed"])


if __name__ == "__main__":
    unittest.main()
