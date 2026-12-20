import unittest
from fractions import Fraction

from enemy_controller import Phase1Battle, phase1_enemies
from runes import Rune, equip_runes
from two_tone import Battle, Stats, enemy_spec, logan_spec, soul_spec


def battle_with_thorns(strength=100):
    count = 4 if strength == 100 else 2
    soul = equip_runes(soul_spec(), [
        Rune("thorns", ("hp", "attack", "speed")) for _ in range(count)]).unit
    return Battle([soul], [enemy_spec("enemy", "Enemy", Stats(1000, 100, 4, 4, 20))])


def begin(battle, uid):
    battle.units[uid].action_progress = Fraction(1)
    assert battle.start_turn(uid)


def thorns_damage(battle):
    return [e for e in battle.events if e["event_type"] == "health.damage"
            and e["mechanic_id"] == "rune.thorns.reflect"]


def attack(battle):
    battle._attack(battle.units["enemy"], ["soul"], "true", 4,
                   mechanic_id="test.attack", distribution="full")


class ThornsTests(unittest.TestCase):
    def test_basic_grants_scaled_shield_and_cooldown(self):
        for strength, percent in [(100, 10), (50, 5)]:
            with self.subTest(strength=strength):
                b = battle_with_thorns(strength)
                begin(b, "soul")
                b.act("soul", "basic", "enemy")
                soul = b.units["soul"]
                self.assertEqual(sum(s.amount for s in soul.shields), (soul.spec.stats.hp * percent + 50) // 100)
                self.assertFalse(b._rune_ready(soul, "thorns"))
                before = sum(s.amount for s in soul.shields)
                begin(b, "soul")
                b.act("soul", "basic", "enemy")
                self.assertEqual(sum(s.amount for s in soul.shields), before)
                begin(b, "soul")
                self.assertFalse(b._rune_ready(soul, "thorns"))
                b.act("soul", "basic", "enemy")
                self.assertEqual(sum(s.amount for s in soul.shields), before)
                begin(b, "soul")
                self.assertTrue(b._rune_ready(soul, "thorns"))
                b.end_turn()

    def test_broken_shield_only_reflects_absorbed_damage(self):
        for strength, percent in [(100, 25), (50, 13)]:
            b = battle_with_thorns(strength)
            b.grant_shield("soul", 20, "soul")
            attack(b)
            hits = thorns_damage(b)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["amount"]["applied"], (20 * percent + 50) // 100)
            self.assertEqual(hits[0]["damage_type"], "true")
            self.assertEqual(b.units["soul"].shields, [])

    def test_no_shield_no_reflect_and_reflect_works_during_cooldown(self):
        b = battle_with_thorns()
        attack(b)
        self.assertEqual(thorns_damage(b), [])
        begin(b, "soul")
        b.act("soul", "basic", "enemy")
        attack(b)
        self.assertEqual(len(thorns_damage(b)), 1)

    def test_reflected_damage_cannot_trigger_reflect(self):
        b = battle_with_thorns()
        b.apply_reflect("enemy", 100, 2, "enemy")
        b.grant_shield("soul", 20, "soul")
        attack(b)
        self.assertEqual(len(thorns_damage(b)), 1)
        self.assertFalse(any(e["mechanic_id"] == "mechanic.reflect"
                             for e in b.events))

    def test_tiger_defeated_by_thorns_cannot_buff_itself(self):
        soul = equip_runes(soul_spec(), [
            Rune("thorns", ("hp", "attack", "speed"))] * 4).unit
        b = Phase1Battle([soul], phase1_enemies(["tiger"]))
        tiger = b.units["tiger_1"]
        tiger.current_hp = 1
        b.grant_shield("soul", 100, "soul")
        b.enemy_special(tiger, "soul")
        self.assertFalse(tiger.alive)
        self.assertEqual(tiger.attack_boost_percent, 0)

    def test_logan_siphons_actual_hp_lost_to_thorns(self):
        logan = equip_runes(logan_spec(), [
            Rune("thorns", ("hp", "attack", "speed"))] * 4).unit
        b = Battle([logan], [enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))])
        b.units["logan"].current_hp = 50
        b.grant_shield("logan", 20, "logan")
        b._attack(b.units["enemy"], ["logan"], "true", 4,
                  mechanic_id="test.attack", distribution="full")
        self.assertEqual(thorns_damage(b)[0]["amount"]["applied"], 5)
        self.assertEqual(b.units["logan"].current_hp, 51)


if __name__ == "__main__":
    unittest.main()
