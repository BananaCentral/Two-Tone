import unittest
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
