import unittest
from fractions import Fraction

from enemy_controller import Phase1Battle, phase1_enemies, run_enemy_turn
from two_tone import Stats, UnitSpec


def allies(count=3, hp=200):
    return [UnitSpec(f"a{i}", f"A{i}", "ally", Stats(hp, 20, 0, 0, 20),
                     basic_damage_type="true") for i in range(count)]


class Phase1EnemyTests(unittest.TestCase):
    def test_roster_and_permanent_passives(self):
        battle = Phase1Battle(allies(), phase1_enemies(["tiger", "unicorn", "bear"]))
        self.assertEqual(battle.units["tiger_1"].effective_speed, 60)
        self.assertEqual(battle.units["unicorn_2"].fortified_percent, 25)
        self.assertEqual(battle.units["bear_3"].spec.defense_ignore_percent, 25)

    def test_tiger_boost_is_after_damage_and_capped(self):
        battle = Phase1Battle(allies(hp=2000), phase1_enemies(["tiger"]))
        tiger = battle.units["tiger_1"]
        for _ in range(7):
            battle.enemy_special(tiger, "a1")
        self.assertEqual(tiger.effective_attack, 90)
        hits = [e for e in battle.events if e["event_type"] == "health.damage"]
        self.assertEqual(hits[0]["amount"]["attacker_attack"], 60)
        self.assertEqual(hits[3]["amount"]["attacker_attack"], 66)

    def test_unicorn_heals_from_actual_hp_removed(self):
        battle = Phase1Battle(allies(hp=10), phase1_enemies(["unicorn"]))
        unicorn = battle.units["unicorn_1"]
        unicorn.current_hp = 50
        battle.enemy_special(unicorn, "a1")
        self.assertEqual(unicorn.current_hp, 56)
        heal = [e for e in battle.events if e["event_type"] == "health.heal"][-1]
        self.assertEqual(heal["amount"]["requested"], 6)

    def test_bear_ultimate_and_recoil(self):
        battle = Phase1Battle(allies(hp=2000), phase1_enemies(["bear"]))
        bear = battle.units["bear_1"]
        from dataclasses import replace
        bear.spec = replace(bear.spec, stats=replace(bear.spec.stats, critical_chance=0))
        battle.enemy_ultimate(bear)
        hits = [e for e in battle.events if e["event_type"] == "health.damage"]
        self.assertEqual([e["amount"]["applied"] for e in hits], [131, 131, 131, 45])
        self.assertEqual(hits[0]["multiplier_quarters"], 7)
        self.assertEqual(bear.current_hp, 405)

    def test_bleed_stacks_and_turn_start(self):
        battle = Phase1Battle(allies(hp=2000), phase1_enemies(["bear"]))
        bear = battle.units["bear_1"]
        for _ in range(3):
            battle.enemy_special(bear, "a1")
        target = battle.units["a1"]
        self.assertEqual(len(target.bleed_stacks), 2)
        before = target.current_hp
        target.action_progress = Fraction(1)
        self.assertTrue(battle.start_turn("a1"))
        self.assertEqual(target.current_hp, before - 40)
        self.assertEqual(len(target.bleed_stacks), 1)
        battle.end_turn()

    def test_fortified_and_defense_ignore(self):
        battle = Phase1Battle(allies(), phase1_enemies(["unicorn", "bear"]))
        unicorn, bear = battle.units["unicorn_1"], battle.units["bear_2"]
        battle._attack(battle.units["a0"], [unicorn.spec.unit_id], "true", 4,
                       mechanic_id="test", distribution="full")
        hit = [e for e in battle.events if e["event_type"] == "health.damage"][-1]
        self.assertEqual(hit["amount"]["applied"], 15)
        raw, factor = battle._apply_defense(bear, unicorn, 75, "physical")
        self.assertEqual(factor, Fraction(94, 100))
        self.assertEqual(raw, 71)

    def test_enemy_turn_categories(self):
        for kind in ("monkey", "goblin", "slime", "tiger", "unicorn", "bear"):
            battle = Phase1Battle(allies(), phase1_enemies([kind]), seed=1)
            uid = f"{kind}_1"
            battle.units[uid].action_progress = Fraction(1)
            self.assertTrue(run_enemy_turn(battle, uid))
            selected = [e for e in battle.events if e["event_type"] == "enemy.action_selected"][-1]
            expected = 1 if kind in ("monkey", "goblin", "slime") else 3 if kind == "bear" else 2
            self.assertEqual(len(selected["amount"]["eligible_categories"]), expected)

    def test_minimal_enemy_turn_preserves_rng_and_event_ids(self):
        for kind in ("monkey", "goblin", "slime", "tiger", "unicorn", "bear"):
            for seed in range(12):
                battles = [Phase1Battle(allies(), phase1_enemies([kind]), seed=seed,
                                        compact_events=True, minimal_events=minimal)
                           for minimal in (False, True)]
                uid = f"{kind}_1"
                for battle in battles:
                    battle.units[uid].action_progress = Fraction(1)
                    self.assertTrue(run_enemy_turn(battle, uid))
                reference, minimal = battles
                self.assertEqual(reference.sequence, minimal.sequence)
                self.assertEqual(reference.rng.getstate(), minimal.rng.getstate())
                for unit_id in reference.units:
                    a, b = reference.units[unit_id], minimal.units[unit_id]
                    self.assertEqual((a.current_hp, a.action_progress, a.stunned_turns),
                                     (b.current_hp, b.action_progress, b.stunned_turns))


if __name__ == "__main__":
    unittest.main()
