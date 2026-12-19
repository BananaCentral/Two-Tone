import unittest
from fractions import Fraction

from enemy_controller import Phase1Battle, monkey_spec
from rating_runner import run_weighted_battle
from two_tone import Battle, Stats, dawn_spec, enemy_spec, logan_spec


class FixedRolls:
    def __init__(self, *rolls):
        self.rolls = iter(rolls)

    def randint(self, low, high):
        return next(self.rolls)


def battle_with_logan():
    return Battle([logan_spec(), dawn_spec()],
                  [enemy_spec("e1", "Enemy", Stats(1000, 20, 4, 4, 20)),
                   enemy_spec("e2", "Enemy", Stats(1000, 20, 4, 4, 20))])


def begin(battle, uid):
    battle.units[uid].action_progress = Fraction(1)
    assert battle.start_turn(uid)


class LoganTests(unittest.TestCase):
    def test_stats_and_shield_cost_stacking(self):
        battle = battle_with_logan()
        begin(battle, "logan")
        battle.act("logan", "blood_shield")
        self.assertEqual(battle.units["logan"].current_hp, 80)
        self.assertEqual(battle.skill_points, 4)
        for uid in ("logan", "dawn"):
            self.assertEqual(sum(s.amount for s in battle.units[uid].shields), 20)
        begin(battle, "logan")
        battle.act("logan", "blood_shield")
        self.assertEqual(battle.units["logan"].current_hp, 60)
        self.assertEqual(sum(s.amount for s in battle.units["dawn"].shields), 40)

    def test_drain_cannot_down_and_no_sp_spent_on_failure(self):
        battle = battle_with_logan()
        battle.units["logan"].current_hp = 20
        begin(battle, "logan")
        self.assertNotIn("blood_shield", [a["action"] for a in battle.available_actions("logan")])
        with self.assertRaises(ValueError):
            battle.act("logan", "blood_shield")
        self.assertEqual(battle.skill_points, 5)
        self.assertEqual(battle.units["logan"].current_hp, 20)

    def test_shields_absorb_after_damage_calculation(self):
        battle = battle_with_logan()
        battle.grant_shield("logan", 5, "logan")
        battle.grant_shield("logan", 20, "dawn")
        battle._attack(battle.units["e1"], ["logan"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        self.assertEqual(battle.units["logan"].current_hp, 100)
        self.assertEqual([s.amount for s in battle.units["logan"].shields], [5])
        battle._attack(battle.units["e1"], ["logan"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        self.assertEqual(battle.units["logan"].current_hp, 85)

    def test_blood_pact_restores_fifteen_percent(self):
        battle = battle_with_logan()
        battle.units["dawn"].current_hp = 10
        battle._siphon(battle.units["dawn"], 100, "test.attack")
        self.assertEqual(battle.units["dawn"].current_hp, 25)
        self.assertEqual(battle.events[-1]["amount"]["percent"], 15)

    def test_siphon_uses_actual_hp_loss_and_caps_heal(self):
        battle = battle_with_logan()
        battle.units["logan"].current_hp = 50
        battle.units["e1"].current_hp = 2
        battle.units["e2"].current_hp = 20
        begin(battle, "logan")
        battle.act("logan", "basic", "e1")
        self.assertEqual(battle.units["logan"].current_hp, 51)
        heals = [e for e in battle.events if e["mechanic_id"] == "logan.blood_pact"]
        self.assertEqual(heals[-1]["amount"]["source_hp_lost"], 5)
        self.assertEqual(heals[-1]["amount"]["applied"], 1)  # 2 + 3 actual HP lost

    def test_ultimate_vitality_and_taunt_refresh(self):
        battle = battle_with_logan()
        logan = battle.units["logan"]
        logan.current_hp = 50
        for count in range(1, 7):
            logan.energy = 100
            battle.act("logan", "blood_thirst")
            self.assertEqual(logan.spec.stats.hp, 100 + 5 * min(count, 5))
            self.assertEqual(logan.blood_vitality_stacks, min(count, 5))
            self.assertEqual(logan.blood_vitality_turns, 2)
            self.assertEqual(len(battle.units["e1"].taunts), 1)
            self.assertEqual(battle.units["e1"].taunts[0].remaining_turns, 3)
        # Siphon heals on each ultimate; Vitality itself preserves the ratio.
        begin(battle, "logan")
        battle.end_turn()
        begin(battle, "logan")
        battle.end_turn()
        self.assertEqual(logan.spec.stats.hp, 100)
        self.assertEqual(logan.blood_vitality_stacks, 0)

    def test_taunts_checked_in_order_and_expire(self):
        battle = battle_with_logan()
        battle.apply_taunt("e1", 25, 3, "logan")
        battle.apply_taunt("e1", 50, 3, "dawn")
        battle.target_random = FixedRolls(26, 50, 25, 100, 100)
        self.assertEqual(battle.resolve_taunt("e1", "dawn", "blast"), "dawn")
        self.assertEqual(battle.resolve_taunt("e1", "dawn", "single"), "logan")
        self.assertEqual(battle.resolve_taunt("e1", "logan", "aoe"), "logan")
        self.assertEqual(battle.resolve_taunt("e1", "logan"), "logan")
        for _ in range(3):
            battle._tick_taunts(battle.units["e1"])
        self.assertFalse(battle.units["e1"].taunts)

    def test_taunt_respects_source_removal(self):
        battle = battle_with_logan()
        battle.apply_taunt("e1", 25, 3, "logan")
        battle.units["logan"].removed = True
        battle.resolve_taunt("e1", "dawn")
        self.assertFalse(battle.units["e1"].taunts)

    def test_basic_hits_shield_before_hp(self):
        battle = battle_with_logan()
        battle.grant_shield("e1", 3, "logan")
        begin(battle, "logan")
        battle.act("logan", "basic", "e1")
        absorbed = [e["amount"]["absorbed"] for e in battle.events
                    if e["event_type"] == "shield.absorbed" and e["target_id"] == "e1"]
        self.assertEqual(sum(absorbed), 3)
        self.assertEqual(battle.units["e1"].current_hp, battle.units["e1"].spec.stats.hp)

    def test_benchmark_runs_reproducibly(self):
        def run():
            return run_weighted_battle([logan_spec(), dawn_spec()], ["monkey"],
                                       "balanced", seed=7, max_turns=200)
        first, second = run(), run()
        self.assertEqual(first, second)
        self.assertIn(first["outcome"], ("ally_victory", "enemy_victory"))

    def test_blood_pact_persists_when_logan_is_downed(self):
        battle = battle_with_logan()
        battle.units["logan"].downed = True
        battle.units["logan"].current_hp = 0
        battle.units["dawn"].current_hp = 20
        battle._attack(battle.units["dawn"], ["e1"], "true", 4,
                       mechanic_id="test.attack", distribution="full")
        self.assertEqual(battle.units["dawn"].current_hp, 25)

    def test_echo_respects_shields_and_siphons_once(self):
        battle = battle_with_logan()
        battle.units["logan"].current_hp = 50
        battle.grant_shield("e1", 2, "logan")
        start = len(battle.events)
        battle._attack(battle.units["logan"], ["e1", "e2"], "true", 4,
                       mechanic_id="test.attack", distribution="full",
                       echo_percent=50, echo_source_id="logan")
        events = battle.events[start:]
        echo = [e for e in events if e["event_type"] == "health.damage"
                and e["mechanic_id"] == "mechanic.echo"]
        self.assertEqual(sum(e["amount"]["applied"] for e in echo), 9)
        heals = [e for e in events if e["event_type"] == "health.heal"
                 and e["mechanic_id"] == "logan.blood_pact"]
        self.assertEqual([e["amount"]["source_hp_lost"] for e in heals], [18, 9])

    def test_rune_recycle_and_unity_on_blood_shield(self):
        from runes import Rune, equip_runes
        for rune in ("recycle", "unity"):
            spec = equip_runes(logan_spec(), [Rune(rune, ("hp", "speed", "physical_defense"))] * 4).unit
            battle = Battle([spec, dawn_spec()],
                            [enemy_spec("e", "Enemy", Stats(1000, 20, 4, 4, 20))])
            begin(battle, "logan")
            battle.act("logan", "blood_shield")
            self.assertFalse(battle._rune_ready(battle.units["logan"], rune))
            if rune == "recycle":
                self.assertEqual(battle.skill_points, 6)
            else:
                self.assertEqual(battle.units["dawn"].action_progress, Fraction(1, 4))

    def test_enemy_blast_special_uses_taunt_primary(self):
        from enemy_controller import tiger_spec
        battle = Phase1Battle([logan_spec(), dawn_spec()],
                              [tiger_spec()], seed=0)
        battle.apply_taunt("tiger", 100, 3, "logan")
        battle.enemy_special(battle.units["tiger"], "dawn")
        action = next(e for e in battle.events if e["event_type"] == "action.resolved"
                      and e["mechanic_id"] == "tiger.special_attack")
        self.assertEqual(action["amount"]["target_ids"], ["logan", "dawn"])
        self.assertTrue(any(e["event_type"] == "chance.rolled"
                            and e["mechanic_id"] == "status.taunt" for e in battle.events))


if __name__ == "__main__":
    unittest.main()
