import unittest

from hpi_attribution import attribute_hpi
from two_tone import Battle, Stats, dawn_spec, enemy_spec, luna_spec, soul_spec


def make_battle(allies):
    return Battle(allies, [enemy_spec("enemy", "Target", Stats(1000, 20, 4, 4, 20))])


def begin(battle, actor):
    battle.units[actor].action_progress = 1
    assert battle.start_turn(actor)


def report(battle):
    return attribute_hpi(battle.events, battle.formation["ally"], battle.formation["enemy"])


class HPIAttributionTests(unittest.TestCase):
    def test_sponsor_splits_damage_and_respects_hp_cap(self):
        battle = make_battle([soul_spec(), dawn_spec()])
        battle.units["enemy"].current_hp = 20
        begin(battle, "dawn")
        battle.act("dawn", "sponsor", target_id="soul")
        begin(battle, "soul")
        battle.act("soul", "basic", target_id="enemy")
        result = report(battle)
        self.assertEqual(result["direct_by_actor"]["soul"], 15)
        self.assertEqual(result["enabled_by_actor"]["dawn"], 5)
        self.assertEqual(result["enemy_hp_removed"], 20)

    def test_amplification_stacks_after_damage_increases(self):
        battle = make_battle([soul_spec(), dawn_spec(), dawn_spec("dawn2")])
        battle.apply_basic_amplification("soul", 50, "dawn")
        battle.apply_basic_amplification("soul", 25, "dawn2")
        battle._attack(battle.units["soul"], ["enemy"], "true", 20,
                       mechanic_id="soul.basic_attack", distribution="full",
                       damage_increase_percent=20, trigger_follow_up=False)
        result = report(battle)
        self.assertEqual(result["enemy_hp_removed"], 210)
        self.assertEqual(result["direct_by_actor"]["soul"], 120)
        self.assertEqual(sum(result["enabled_by_actor"].values()), 90)

    def test_sponsor_multiplies_soul_enhance(self):
        battle = make_battle([soul_spec(), dawn_spec()])
        begin(battle, "dawn")
        battle.act("dawn", "sponsor", target_id="soul")
        begin(battle, "soul")
        battle.act("soul", "enhance")
        battle.act("soul", "basic", target_id="enemy")
        result = report(battle)
        self.assertEqual(result["enemy_hp_removed"], 60)
        self.assertEqual(result["direct_by_actor"]["soul"], 30)
        self.assertEqual(result["enabled_by_actor"]["dawn"], 30)
        self.assertEqual(battle.units["soul"].next_basic_amplification_percent, 0)

    def test_vulnerability_is_credited_to_source(self):
        battle = make_battle([soul_spec(), luna_spec()])
        battle.apply_vulnerability("enemy", 100, 2, "luna")
        begin(battle, "soul")
        battle.act("soul", "basic", target_id="enemy")
        result = report(battle)
        self.assertEqual(result["direct_by_actor"]["soul"], 15)
        self.assertEqual(result["enabled_by_actor"]["luna"], 15)

    def test_advance_credits_dawn_for_advanced_turn(self):
        battle = make_battle([soul_spec(), dawn_spec()])
        battle.units["dawn"].energy = 100
        begin(battle, "dawn")
        battle.act("dawn", "investment_ultimate", target_id="soul")
        battle.end_turn()
        assert battle.start_turn("soul")
        battle.act("soul", "basic", target_id="enemy")
        result = report(battle)
        self.assertEqual(result["enabled_by_actor"]["dawn"], 15)
        self.assertEqual(result["direct_by_actor"]["soul"], 0)

    def test_dawn_starting_sp_enables_only_extra_enhances(self):
        battle = make_battle([soul_spec(), dawn_spec()])
        begin(battle, "soul")
        for _ in range(5):
            battle.act("soul", "enhance")
        battle.act("soul", "basic")
        result = report(battle)
        self.assertEqual(result["direct_by_actor"]["soul"], 60)
        self.assertEqual(result["enabled_by_actor"]["dawn"], 30)
        self.assertEqual(result["enemy_hp_removed"], 90)

    def test_ricochet_belongs_to_luna(self):
        battle = make_battle([soul_spec(), luna_spec()])
        begin(battle, "luna")
        battle.act("luna", "basic")
        begin(battle, "soul")
        battle.act("soul", "basic", target_id="enemy")
        ricochets = [e for e in battle.events if e["event_type"] == "health.damage"
                     and e["mechanic_id"] == "luna.ricochet"]
        self.assertTrue(ricochets)
        self.assertEqual({e["actor_id"] for e in ricochets}, {"luna"})
        self.assertEqual(sum(report(battle)["hpi_by_actor"].values()),
                         report(battle)["enemy_hp_removed"])


if __name__ == "__main__":
    unittest.main()
