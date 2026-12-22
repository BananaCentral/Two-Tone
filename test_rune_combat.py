import unittest
from fractions import Fraction
from two_tone import Battle, Stats, dawn_spec, dylan_spec, enemy_spec, luna_spec, soul_spec
from runes import Rune, equip_runes


def equipped(spec, name, strength=100):
    count = 4 if strength == 100 else 2
    return equip_runes(spec, [Rune(name, ("hp", "speed", "physical_defense"))] * count).unit


def battle_with(*allies):
    return Battle(allies, [enemy_spec("e1", "One", Stats(1000, 20, 4, 4, 20)),
                           enemy_spec("e2", "Two", Stats(1000, 20, 4, 4, 20))])


def begin(battle, uid):
    battle.units[uid].action_progress = 1
    assert battle.start_turn(uid)


class RuneCombatTests(unittest.TestCase):
    def test_amplify_cooldown_when_basic_only_hits_shield(self):
        b = battle_with(equipped(soul_spec(), "amplify"))
        b.grant_shield("e1", 1000, "e1")
        begin(b, "soul")
        b.act("soul", "enhance")
        b.act("soul", "basic", "e1")
        self.assertFalse(b._rune_ready(b.units["soul"], "amplify"))
        self.assertEqual(b.units["e1"].current_hp, 1000)

    def test_amplify_and_cooldown(self):
        b = battle_with(equipped(soul_spec(), "Amplify"), dawn_spec())
        b.apply_basic_amplification("soul", 100, "dawn")
        begin(b, "soul")
        b.act("soul", "enhance")
        b.act("soul", "basic", "e1")
        damage = [e["amount"]["applied"] for e in b.events
                  if e["event_type"] == "health.damage" and e["mechanic_id"] == "soul.basic_attack"]
        self.assertEqual(damage, [66])  # 30 × 2.2, including Sponsor and Amplify
        self.assertFalse(b._rune_ready(b.units["soul"], "amplify"))
        begin(b, "soul")
        self.assertFalse(b._rune_ready(b.units["soul"], "amplify"))
        b.end_turn()
        begin(b, "soul")
        self.assertTrue(b._rune_ready(b.units["soul"], "amplify"))
        b.end_turn()

    def test_amplify_stacks_caps_and_resets(self):
        for strength, per_stack in ((100, 20), (50, 10)):
            with self.subTest(strength=strength):
                b = battle_with(equipped(soul_spec(), "amplify", strength))
                b.skill_points = 10
                begin(b, "soul")
                b.act("soul", "basic", "e1")
                self.assertTrue(b._rune_ready(b.units["soul"], "amplify"))
                begin(b, "soul")
                for _ in range(5):
                    b.act("soul", "enhance")
                self.assertEqual(b.units["soul"].next_basic_amplification_percent, 3 * per_stack)
                b.act("soul", "basic")
                self.assertFalse(b._rune_ready(b.units["soul"], "amplify"))
                self.assertNotIn("soul", b.amplify_pending)
                self.assertEqual(b.units["soul"].next_basic_amplification_percent, 0)
                begin(b, "soul")
                b.act("soul", "enhance")
                self.assertEqual(b.units["soul"].next_basic_amplification_percent, 0)
                b.end_turn()
                begin(b, "soul")
                b.skill_points = 1
                b.act("soul", "enhance")
                self.assertEqual(b.units["soul"].next_basic_amplification_percent, per_stack)
                b.end_turn()

    def test_recycle_enhance_and_half_strength(self):
        b = battle_with(equipped(soul_spec(), "recycle", 50))
        begin(b, "soul")
        b.act("soul", "enhance")
        self.assertEqual(b.skill_points, 3)
        b.act("soul", "enhance")
        self.assertEqual(b.skill_points, 2)
        b.end_turn()
        for _ in range(2):
            begin(b, "soul")
            self.assertFalse(b._rune_ready(b.units["soul"], "recycle"))
            b.end_turn()
        begin(b, "soul")
        self.assertTrue(b._rune_ready(b.units["soul"], "recycle"))

    def test_aftermath_echo(self):
        b = battle_with(equipped(dylan_spec(), "aftermath", 50))
        begin(b, "dylan")
        b.act("dylan", "first_strike", "e1")
        events = [e for e in b.events if e["event_type"] == "health.damage"]
        self.assertEqual(sum(e["amount"]["calculated"] for e in events
                             if e["mechanic_id"] == "mechanic.echo"),
                         (events[0]["amount"]["applied"] + 2) // 4)
        self.assertFalse(b._rune_ready(b.units["dylan"], "aftermath"))

    def test_unity_only_on_wearer_targeting_other_ally(self):
        b = battle_with(equipped(dawn_spec(), "unity", 50), soul_spec())
        begin(b, "dawn")
        with self.assertRaises(ValueError):
            b.act("dawn", "sponsor", "dawn")
        self.assertTrue(b._rune_ready(b.units["dawn"], "unity"))
        b.act("dawn", "sponsor", "soul")
        self.assertEqual(b.units["soul"].action_progress, __import__("fractions").Fraction(1, 8))
        self.assertFalse(b._rune_ready(b.units["dawn"], "unity"))
        self.assertEqual(b.units["dawn"].action_progress, __import__("fractions").Fraction(1, 8))
        for _ in range(2):
            begin(b, "dawn")
            self.assertFalse(b._rune_ready(b.units["dawn"], "unity"))
            b.end_turn()
        begin(b, "dawn")
        self.assertTrue(b._rune_ready(b.units["dawn"], "unity"))
        b.end_turn()

    def test_dark_matter_ultimate(self):
        b = battle_with(equipped(dawn_spec(), "dark_matter"), soul_spec())
        b.units["dawn"].energy = 100
        b.act("dawn", "investment_ultimate", "soul")
        self.assertEqual(b.units["e1"].action_progress, Fraction(-4, 5))
        self.assertEqual(b.units["e2"].action_progress, Fraction(-4, 5))
        self.assertTrue(b._rune_ready(b.units["dawn"], "dark_matter"))
        self.assertEqual(set(b.dark_matter_immunity), {"e1", "e2"})

    def test_vitality_preserves_equipment(self):
        b = battle_with(equipped(luna_spec(), "amplify"))
        b.vitality("luna", 20, "luna")
        self.assertTrue(b._rune_ready(b.units["luna"], "amplify"))


if __name__ == "__main__":
    unittest.main()
