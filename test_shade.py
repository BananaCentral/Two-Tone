import unittest

from two_tone import Battle, Stats, dylan_spec, enemy_spec, shade_spec, soul_spec
from runes import Rune, equip_runes


class AlwaysProc:
    def randint(self, low, high):
        return low


def make_battle(shade=None):
    enemies = [enemy_spec(f"e{i}", f"Enemy {i}", Stats(1000, 20, 4, 4, 20))
               for i in range(3)]
    battle = Battle([shade or shade_spec(), dylan_spec(), soul_spec()], enemies)
    battle.mechanic_rng = AlwaysProc()
    return battle


def begin(battle, uid):
    battle.units[uid].action_progress = 1
    assert battle.start_turn(uid)


class ShadeTests(unittest.TestCase):
    def test_shadow_cast_and_full_aoe(self):
        battle = make_battle()
        begin(battle, "shade")
        battle.act("shade", "basic")
        rolls = [e for e in battle.events if e["mechanic_id"] == "shade.shadow_cast.delay"]
        self.assertEqual(rolls[-1]["amount"]["chance_percent"], 25)
        delays = [e for e in battle.events if e["mechanic_id"] == "shade.basic_attack.delay"]
        self.assertEqual(len(delays), 3)
        self.assertTrue(all(e["amount"]["action_delay_percent"] == 25 for e in delays))

    def test_eclipse_and_desolated_prison(self):
        battle = make_battle()
        shade = battle.units["shade"]
        for uid in battle.formation["ally"]:
            battle.units[uid].current_hp -= 20
            battle.units[uid].energy = 0
        begin(battle, "shade")
        before_sp = battle.skill_points
        battle.act("shade", "eclipse")
        self.assertEqual(battle.skill_points, before_sp - 1)
        self.assertEqual(shade.energy, 15)
        self.assertEqual(battle.units["dylan"].energy, 5)
        self.assertEqual(battle.units["dylan"].current_hp, 43)
        shade.energy = 120
        battle.act("shade", "desolated_prison")
        battle.skill_points = 0
        begin(battle, "shade")
        self.assertEqual([a["action"] for a in battle.available_actions("shade")], ["eclipse"])
        with self.assertRaises(ValueError):
            battle.act("shade", "basic")
        battle.act("shade", "eclipse")
        self.assertEqual(shade.desolated_prison_turns, 1)
        begin(battle, "shade")
        battle.act("shade", "eclipse")
        self.assertEqual(shade.desolated_prison_turns, 0)

    def test_desolated_prison_once_per_ally_per_turn(self):
        battle = make_battle()
        battle.units["soul"].follow_up_charges = 0
        battle.units["shade"].energy = 120
        battle.act("shade", "desolated_prison")
        begin(battle, "dylan")
        battle._trigger_shade_desolated_prison(battle.units["dylan"], "test")
        battle._trigger_shade_desolated_prison(battle.units["dylan"], "test")
        def attacks():
            return [e for e in battle.events if e["event_type"] == "action.resolved"
                    and e["mechanic_id"] == "shade.basic_attack"]
        self.assertEqual(len(attacks()), 1)
        battle.end_turn()
        begin(battle, "soul")
        battle._trigger_shade_desolated_prison(battle.units["dylan"], "test")
        self.assertEqual(len(attacks()), 2)
        battle.end_turn()

    def test_shadow_cast_boosts_party_procs(self):
        from two_tone import tsunade_spec
        battle = Battle([shade_spec(), tsunade_spec()], [enemy_spec("e", "Enemy", Stats(1000, 20, 4, 4, 20))])
        battle.mechanic_rng = AlwaysProc()
        battle._tsunade_roll(battle.units["tsunade"], "test", 40)
        event = next(e for e in reversed(battle.events) if e["event_type"] == "chance.rolled")
        self.assertEqual(event["amount"]["chance_percent"], 50)
        battle.units["shade"].current_hp = 0
        battle.units["shade"].downed = True
        battle._tsunade_roll(battle.units["tsunade"], "test", 40)
        event = next(e for e in reversed(battle.events) if e["event_type"] == "chance.rolled")
        self.assertEqual(event["amount"]["chance_percent"], 40)

    def test_shadow_cast_boosts_party_critical_chance(self):
        battle = make_battle()
        self.assertEqual(battle._critical_chance(battle.units["shade"]), 12.5)
        self.assertEqual(battle._critical_chance(battle.units["dylan"]), 12.5)
        self.assertEqual(battle.state()["units"]["soul"]["critical_chance"], 12.5)
        battle.units["shade"].downed = True
        self.assertEqual(battle._critical_chance(battle.units["dylan"]), 10)

    def test_automatic_basic_activates_thorns(self):
        rune = Rune("thorns", ("hp", "attack", "speed"))
        battle = make_battle(equip_runes(shade_spec(), [rune] * 4).unit)
        battle.units["shade"].energy = 120
        battle.act("shade", "desolated_prison")
        begin(battle, "dylan")
        battle._trigger_shade_desolated_prison(battle.units["dylan"], "test")
        self.assertTrue(battle.units["shade"].shields)
        battle.end_turn()

    def test_phase_one_controller_handles_automatic_basic(self):
        from enemy_controller import Phase1Battle
        battle = Phase1Battle([shade_spec(), dylan_spec()],
                              [enemy_spec("e", "Enemy", Stats(1000, 20, 4, 4, 20))], seed=1)
        battle.units["shade"].energy = 120
        battle.act("shade", "desolated_prison")
        begin(battle, "dylan")
        battle.act("dylan", "basic", "e")
        self.assertTrue(any(e["mechanic_id"] == "shade.basic_attack" for e in battle.events))
