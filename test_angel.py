import unittest

from enemy_controller import Phase1Battle, phase1_enemies
from two_tone import Stats, angel_spec, dawn_spec, soul_spec
from rating_report import CHARACTER_FACTORIES
from runes import Rune, equip_runes


class AngelTests(unittest.TestCase):
    def battle(self):
        return Phase1Battle([angel_spec()], phase1_enemies(["monkey"] * 3))

    def start(self, battle):
        # Make the next Angel turn ready without changing other units.
        battle.units["angel"].action_progress = 1
        self.assertTrue(battle.start_turn("angel"))

    def test_stats_and_hydration(self):
        b = self.battle()
        a = b.units["angel"]
        self.assertEqual(CHARACTER_FACTORIES["angel"]().stats, Stats(125, 20, 3, 3, 25, 10))
        a.current_hp = 50
        self.start(b)
        self.assertEqual(a.current_hp, 56)
        b.act("angel", "basic", "monkey_1")
        a.current_hp = 120
        self.start(b)
        self.assertEqual(a.current_hp, 125)
        b.act("angel", "basic", "monkey_1")

    def test_slow_refresh_and_expiration(self):
        b = self.battle()
        self.start(b)
        b.act("angel", "basic", "monkey_1")
        target = b.units["monkey_1"]
        self.assertEqual(target.effective_speed, 15)
        for remaining in (1, 0):
            target.action_progress = 1
            self.assertTrue(b.start_turn("monkey_1"))
            b.end_turn()
            self.assertEqual(target.slows[0]["remaining_turns"] if target.slows else 0, remaining)
        self.assertEqual(target.effective_speed, 20)

    def test_tidal_rotation_and_resources(self):
        b = self.battle()
        for mode, shape, multiplier in ((0, "aoe", 2), (1, "blast", 5), (2, "single", 8), (0, "aoe", 2)):
            a = b.units["angel"]
            self.assertEqual(a.tidal_wave_mode, mode)
            self.start(b)
            b.skill_points = 3
            before_energy = a.energy
            b.act("angel", "tidal_wave", "monkey_2" if mode else None)
            self.assertEqual(b.skill_points, 2)
            self.assertEqual(a.energy, min(a.spec.ultimate_cost, before_energy + 20))
            event = next(e for e in reversed(b.events) if e["mechanic_id"] == "angel.tidal_wave"
                         and e["event_type"] == "action.resolved")
            self.assertEqual(event["amount"]["multiplier_quarters"], multiplier)
            self.assertEqual(event["amount"]["target_shape"] if "target_shape" in event["amount"]
                             else event.get("target_shape"), shape)

    def test_monsoon_spring_heals_each_other_ally(self):
        b = Phase1Battle([angel_spec(), dawn_spec(), soul_spec()], phase1_enemies(["monkey"] * 3))
        a = b.units["angel"]
        a.current_hp = 80
        b.units["dawn"].current_hp = 40
        b.units["soul"].current_hp = 30
        a.energy = 100
        b.act("angel", "monsoon_spring")
        self.assertEqual(a.current_hp, 60)
        self.assertEqual(a.energy, 0)
        self.assertEqual(b.units["dawn"].current_hp, 60)
        self.assertEqual(b.units["soul"].current_hp, 50)
        drain = next(e for e in b.events if e["mechanic_id"] == "angel.monsoon_spring"
                     and e["event_type"] == "health.drain")
        self.assertEqual(drain["amount"]["applied"], 20)
        hits = [e for e in b.events if e["mechanic_id"] == "angel.monsoon_spring"
                and e["event_type"] == "health.damage"]
        self.assertEqual(hits, [])

    def test_monsoon_does_not_revive_or_drain_to_zero(self):
        b = Phase1Battle([angel_spec(), dawn_spec()], phase1_enemies(["monkey"]))
        b.units["angel"].current_hp = 1
        b.units["angel"].energy = 100
        b.units["dawn"].current_hp = 0
        b.units["dawn"].downed = True
        b.act("angel", "monsoon_spring")
        self.assertEqual(b.units["angel"].current_hp, 1)
        self.assertEqual(b.units["dawn"].current_hp, 0)

    def test_monsoon_empowers_hydration_for_two_turns_and_refreshes(self):
        b = self.battle()
        a = b.units["angel"]
        a.current_hp = 80
        a.energy = 100
        b.act("angel", "monsoon_spring")
        for expected, remaining in ((73, 1), (86, 0), (92, 0)):
            self.start(b)
            self.assertEqual(a.current_hp, expected)
            self.assertEqual(a.empowered_hydration_turns, remaining)
            b.act("angel", "basic", "monkey_1")
        a.energy = 100
        b.act("angel", "monsoon_spring")
        self.start(b)
        b.act("angel", "basic", "monkey_1")
        a.energy = 100
        b.act("angel", "monsoon_spring")
        self.assertEqual(a.empowered_hydration_turns, 2)

    def test_skill_triggers_runes(self):
        for rune in ("recycle", "eternal_sun", "aftermath"):
            with self.subTest(rune=rune):
                spec = equip_runes(angel_spec(), [Rune(rune, ("hp", "attack", "speed"))] * 4).unit
                b = Phase1Battle([spec], phase1_enemies(["monkey"] * 3))
                self.start(b)
                b.act("angel", "tidal_wave")
                self.assertTrue(any(e["mechanic_id"].startswith("rune." + rune)
                                    for e in b.events))


if __name__ == "__main__":
    unittest.main()
