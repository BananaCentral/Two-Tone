import unittest
from dataclasses import replace

from runes import Rune, equip_runes
from two_tone import Battle, Stats, dylan_spec, enemy_spec, soul_spec


def make_battle(spec):
    enemies = [enemy_spec(f"e{i}", f"Enemy {i}", Stats(1000, 20, 4, 4, 20))
               for i in range(3)]
    return Battle([spec], enemies)


def begin(battle, uid):
    battle.units[uid].action_progress = 1
    assert battle.start_turn(uid)


class DylanSoulTests(unittest.TestCase):
    def test_lethality_critical_threshold_is_per_hit(self):
        for chance, expected_removed in ((0, False), (100, True)):
            with self.subTest(critical_chance=chance):
                spec = dylan_spec()
                spec = replace(spec, stats=replace(spec.stats, critical_chance=chance))
                battle = make_battle(spec)
                target = battle.units["e1"]
                target.current_hp = 160
                target.marks["lethality"] = 1
                begin(battle, "dylan")
                battle.act("dylan", "basic", "e1")
                self.assertEqual(target.removed, expected_removed)
                if not expected_removed:
                    self.assertEqual(target.marks["lethality"], 1)
                else:
                    event = next(e for e in battle.events if e["mechanic_id"] == "dylan.lethality"
                                 and e["event_type"] == "unit.removed")
                    self.assertEqual(event["amount"]["threshold_percent"], 15)

    def test_lethality_requires_existing_mark_and_respects_boundaries(self):
        for hp, critical, marked, removed in (
                (100, False, True, True), (101, False, True, False),
                (150, True, True, True), (151, True, True, False),
                (90, True, False, False)):
            with self.subTest(hp=hp, critical=critical, marked=marked):
                battle = make_battle(dylan_spec())
                target = battle.units["e1"]
                target.current_hp = hp
                if marked:
                    target.marks["lethality"] = 1
                battle._resolve_lethality(battle.units["dylan"], target, marked,
                                          "test.action", critical=critical)
                self.assertEqual(target.removed, removed)
                if marked and not removed:
                    self.assertEqual(target.marks["lethality"], 1)

    def test_dylan_stats_and_basic_stacks(self):
        battle = make_battle(dylan_spec())
        unit = battle.units["dylan"]
        self.assertEqual(unit.spec.stats, Stats(50, 35, 2, 2, 35, 10))
        for n in range(1, 6):
            begin(battle, "dylan")
            battle.act("dylan", "basic", "e1")
            self.assertEqual(len(unit.timed_critical_boosts), min(n, 4))
            self.assertEqual(unit.effective_critical_chance, 10 + min(n, 4) * 0.5)
        self.assertEqual([b.remaining_turns for b in unit.timed_critical_boosts], [2] * 4)
        begin(battle, "dylan")
        battle.end_turn()
        self.assertEqual(len(unit.timed_critical_boosts), 4)
        begin(battle, "dylan")
        battle.end_turn()
        self.assertEqual(unit.effective_critical_chance, 10)

    def test_dylan_critical_boost_scales_with_sharpness(self):
        rune = Rune("sharpness", ("hp", "attack", "speed"))
        battle = make_battle(equip_runes(dylan_spec(), [rune] * 4).unit)
        begin(battle, "dylan")
        battle.act("dylan", "basic", "e1")
        self.assertEqual(battle.units["dylan"].effective_critical_chance, 15.75)

    def test_soul_enhance_cap_energy_and_targets(self):
        spec = soul_spec()
        spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
        battle = make_battle(spec)
        battle.max_skill_points = 10
        battle.skill_points = 10
        soul = battle.units["soul"]
        soul.energy = 0
        begin(battle, "soul")
        for _ in range(5):
            battle.act("soul", "enhance")
        self.assertEqual((soul.enhance_stacks, soul.energy, battle.skill_points), (5, 100, 5))
        self.assertNotIn("enhance", [a["action"] for a in battle.available_actions("soul")])
        with self.assertRaises(ValueError):
            battle.act("soul", "enhance")
        battle.act("soul", "basic", "e1")
        self.assertEqual(soul.enhance_stacks, 0)
        event = next(e for e in battle.events if e["mechanic_id"] == "soul.basic_attack"
                     and e["event_type"] == "action.resolved")
        self.assertEqual(len(event["amount"]["target_ids"]), 3)
        self.assertEqual(event["amount"]["multiplier_quarters"], 18)

    def test_soul_target_thresholds(self):
        for stacks, count in ((0, 1), (2, 1), (3, 3), (4, 3), (5, 3)):
            with self.subTest(stacks=stacks):
                battle = make_battle(soul_spec())
                battle.units["soul"].enhance_stacks = stacks
                begin(battle, "soul")
                self.assertEqual(len(battle._soul_basic_targets("e1")), count)
                if stacks in (3, 4):
                    self.assertEqual(len(battle._soul_basic_targets("e0")), 2)
