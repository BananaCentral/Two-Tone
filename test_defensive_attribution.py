import unittest
from dataclasses import replace
from fractions import Fraction

from hpi_attribution import attribute_hpi
from two_tone import Battle, Stats, dawn_spec, enemy_spec, logan_spec


def battle():
    return Battle([logan_spec(), dawn_spec()],
                  [enemy_spec("enemy", "Enemy", Stats(1000, 60, 4, 4, 20),
                              damage_type="true")])


def begin(b, uid):
    b.units[uid].action_progress = Fraction(1)
    assert b.start_turn(uid)


def report(b):
    return attribute_hpi(b.events, b.formation["ally"], b.formation["enemy"])


class DefensiveAttributionTests(unittest.TestCase):
    def test_benchmark_can_remove_shield_without_refunding_costs(self):
        logan = replace(logan_spec(), disabled_mechanics=("logan.blood_shield.protection",))
        b = Battle([logan, dawn_spec()],
                   [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        begin(b, "logan")
        b.act("logan", "blood_shield")
        self.assertEqual(b.units["logan"].current_hp, 80)
        self.assertEqual(b.skill_points, 4)
        self.assertFalse(b.units["dawn"].shields)

    def test_benchmark_can_remove_blood_pact(self):
        logan = replace(logan_spec(), disabled_mechanics=("logan.blood_pact",))
        b = Battle([logan, dawn_spec()],
                   [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        b.units["dawn"].current_hp = 30
        b._siphon(b.units["dawn"], 20, "test")
        self.assertEqual(b.units["dawn"].current_hp, 30)

    def test_benchmark_can_remove_taunt_without_removing_ultimate(self):
        logan = replace(logan_spec(), disabled_mechanics=("logan.blood_thirst.taunt",))
        b = Battle([logan, dawn_spec()],
                   [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        b.units["logan"].energy = 100
        b.act("logan", "blood_thirst")
        self.assertFalse(b.units["enemy"].taunts)
        self.assertEqual(b.units["logan"].energy, 0)
        self.assertLess(b.units["enemy"].current_hp, 1000)

    def test_shield_only_credits_damage_enabled_by_survival(self):
        b = battle()
        begin(b, "logan")
        b.act("logan", "blood_shield")
        b._attack(b.units["enemy"], ["dawn"], "true", 4,
                  mechanic_id="test.enemy", distribution="full")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        r = report(b)
        self.assertEqual(r["enabled_by_actor"]["logan"], 26)
        self.assertEqual(r["direct_by_actor"]["dawn"], 0)
        self.assertEqual(r["defensive_by_actor"]["logan"]["shield_absorbed"], 20)
        self.assertEqual(r["enemy_hp_removed"], sum(r["hpi_by_actor"].values()))

    def test_compact_report_preserves_credit_and_conservation(self):
        b = battle()
        begin(b, "logan")
        b.act("logan", "blood_shield")
        b._attack(b.units["enemy"], ["dawn"], "true", 4,
                  mechanic_id="test.enemy", distribution="full")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        full = report(b)
        compact = attribute_hpi(b.events, b.formation["ally"], b.formation["enemy"],
                                include_records=False)
        self.assertEqual(compact, {**full, "records": []})
        for record in full["records"]:
            self.assertEqual(record["applied"], record["direct"] +
                             sum(record["enabled"].values()) + record["unassigned"])

    def test_nonlethal_damage_does_not_award_survival_credit(self):
        b = battle()
        b.units["enemy"].spec = enemy_spec("enemy", "Enemy", Stats(1000, 10, 4, 4, 20),
                                            damage_type="true")
        begin(b, "logan")
        b.act("logan", "blood_shield")
        b._attack(b.units["enemy"], ["dawn"], "true", 4,
                  mechanic_id="test.enemy", distribution="full")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        self.assertEqual(report(b)["enabled_by_actor"]["logan"], 0)

    def test_unused_shield_and_healing_do_not_create_offensive_credit(self):
        b = battle()
        begin(b, "logan")
        b.act("logan", "blood_shield")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        r = report(b)
        self.assertEqual(r["enabled_by_actor"]["logan"], 0)
        self.assertEqual(r["defensive_by_actor"]["logan"]["shield_absorbed"], 0)

    def test_siphon_can_enable_a_later_turn(self):
        b = battle()
        b._fixed_hp_damage(b.units["dawn"], 40, "enemy", "test.damage")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        b._fixed_hp_damage(b.units["dawn"], 12, "enemy", "test.damage")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        r = report(b)
        self.assertEqual(r["enabled_by_actor"]["logan"], 26)
        self.assertEqual(r["direct_by_actor"]["dawn"], 26)
        self.assertGreater(r["defensive_by_actor"]["logan"]["hp_restored"], 0)

    def test_taunt_can_enable_an_ally_turn(self):
        b = battle()
        b.apply_taunt("enemy", 100, 3, "logan")
        begin(b, "enemy")
        b.act("enemy", "basic", "dawn")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        r = report(b)
        self.assertEqual(r["enabled_by_actor"]["logan"], 26)
        self.assertEqual(r["defensive_by_actor"]["logan"]["taunt_redirects"], 1)
        self.assertEqual(r["defensive_by_actor"]["logan"]["redirected_hp_lost_by_taunter"], 60)

    def test_taunt_same_target_does_not_credit(self):
        b = battle()
        b.apply_taunt("enemy", 100, 3, "logan")
        begin(b, "enemy")
        b.act("enemy", "basic", "logan")
        begin(b, "dawn")
        b.act("dawn", "basic", "enemy")
        r = report(b)
        self.assertEqual(r["enabled_by_actor"]["logan"], 0)
        self.assertEqual(r["defensive_by_actor"]["logan"]["taunt_redirects"], 0)


if __name__ == "__main__":
    unittest.main()
