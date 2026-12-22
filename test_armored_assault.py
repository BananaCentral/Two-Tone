import unittest
from dataclasses import replace

from runes import Rune, equip_runes
from two_tone import Battle, Stats, dylan_spec, enemy_spec


def equipped(pieces=4, disabled=False):
    spec = dylan_spec()
    spec = replace(spec, stats=Stats(100, 10, 5, 5, 20, 0))
    # Equip without changing the stats used in the example.
    spec = replace(spec, rune_set_strengths=(("armored_assault", 100 if pieces == 4 else 50),),
                   disabled_mechanics=frozenset({"rune.armored_assault"}) if disabled else frozenset())
    return spec


class ArmoredAssaultTests(unittest.TestCase):
    def test_synergy_accounts_for_defense_and_attack(self):
        from rune_synergy import rune_affinity_score, ranked_sets, stat_shortlist
        team = ("logan", "dylan", "dawn", "soul")
        self.assertGreater(rune_affinity_score("logan", team, "armored_assault"),
                           rune_affinity_score("dylan", team, "armored_assault"))
        self.assertIn(("armored_assault",) * 4, ranked_sets("logan", team, separate=True))
        self.assertGreater(rune_affinity_score("logan", team, "armored_assault", 100),
                           rune_affinity_score("logan", team, "armored_assault", 50))
        for sets in (("armored_assault",) * 4, ("armored_assault",) * 2 + ("thorns",) * 2):
            layouts = [layout for _, layout in stat_shortlist("logan", sets=sets, team=team)]
            self.assertTrue(any(sum("physical_defense" in t for t in layout) >= 2
                                and sum("magical_defense" in t for t in layout) >= 2
                                for layout in layouts))

    def test_conversion_and_actual_stats(self):
        for pieces, disabled, expected in ((4, False, 22), (2, False, 17), (4, True, 10)):
            with self.subTest(pieces=pieces, disabled=disabled):
                b = Battle([equipped(pieces, disabled)], [enemy_spec("e", "E", Stats(1000, 20, 0, 0, 20))])
                actor = b.units["dylan"]
                self.assertEqual(actor.effective_attack, 10)
                self.assertEqual(actor.effective_defenses, (5, 5))
                self.assertEqual(actor.damage_attack, expected)

    def test_attack_uses_replacement_and_reports_both_values(self):
        b = Battle([equipped()], [enemy_spec("e", "E", Stats(1000, 20, 0, 0, 20))])
        b.units["dylan"].action_progress = 1
        self.assertTrue(b.start_turn("dylan"))
        b.act("dylan", "basic", "e")
        hit = next(e for e in b.events if e["event_type"] == "health.damage")
        self.assertEqual(hit["amount"]["attacker_attack"], 10)
        self.assertEqual(hit["amount"]["damage_attack"], 22)
        self.assertEqual(hit["amount"]["applied"], 11)

    def test_equipment_and_dynamic_attack_boost(self):
        rune = Rune("armored_assault", ("hp", "attack", "speed"))
        spec = equip_runes(replace(dylan_spec(), stats=Stats(100, 10, 5, 5, 20, 0)),
                           [rune] * 4).unit
        self.assertEqual(dict(spec.rune_set_strengths)["armored_assault"], 100)
        b = Battle([spec], [enemy_spec("e", "E", Stats(1000, 20, 0, 0, 20))])
        actor = b.units["dylan"]
        self.assertEqual(actor.damage_attack, 26)  # 30 Attack converts to 6.
        actor.attack_boost_percent = 50
        self.assertEqual(actor.effective_attack, 45)
        self.assertEqual(actor.damage_attack, 29)


if __name__ == "__main__":
    unittest.main()
