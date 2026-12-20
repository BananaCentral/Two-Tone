import unittest

from content_tags import CHARACTERS, STAT_TAGS, STATS, find_content, validate_profiles
from rating_report import CHARACTER_FACTORIES
from rune_synergy import STAT_SYNERGIES, stat_affinities, stat_shortlist, rune_stat_links
from runes import Rune, STAT_NAMES, equip_runes


class StatSynergyTests(unittest.TestCase):
    def test_stat_registry_and_allocated_rune_tags(self):
        self.assertEqual(set(STAT_TAGS), set(STAT_NAMES))
        self.assertEqual(set(STATS), set(STAT_NAMES))
        self.assertTrue(validate_profiles())
        from rune_synergy import validate_allocation_rules
        self.assertTrue(validate_allocation_rules())
        rune = Rune("thorns", ("hp", "speed", "critical_chance"))
        self.assertLessEqual({"stat.hp", "stat.speed", "stat.critical_chance", "effect.reflect"},
                             rune.content_tags)
        self.assertEqual([p.id for p in find_content("stat", ["stat.critical_chance"])],
                         ["critical_chance"])

    def test_scaling_is_scoped_to_abilities(self):
        self.assertIn("blood_shield", stat_affinities("logan")["hp"])
        self.assertIn("hydration", stat_affinities("angel")["hp"])
        self.assertIn("monsoon_spring", stat_affinities("angel")["hp"])
        self.assertNotIn("radiant_glow", stat_affinities("aurora")["hp"])
        self.assertIn("radiant_glow", {n for n, tags in CHARACTERS["aurora"].abilities
                                       if "scaling.target_max_hp" in tags})
        for name in CHARACTERS:
            self.assertTrue(stat_affinities(name)["critical_chance"])
            self.assertEqual(set(stat_affinities(name)), set(STAT_NAMES))
        self.assertFalse(STAT_SYNERGIES["physical_defense"])

    def test_rune_stat_links_require_matching_allocations_and_abilities(self):
        rune = Rune("amplify", ("attack", "critical_chance", "speed"))
        self.assertEqual(len(rune_stat_links("soul", rune)), 2)
        thorns = Rune("thorns", ("hp", "attack", "speed"))
        self.assertEqual(rune_stat_links("logan", thorns), (("hp", "action.basic_attack"),))
        self.assertFalse(rune_stat_links("logan", rune) == ())
        self.assertFalse(rune_stat_links("logan", Rune("thorns", ("attack", "speed", "critical_chance"))))
        self.assertFalse(rune_stat_links("soul", Rune("thorns", ("attack", "speed", "critical_chance"))))

    def test_shortlists_are_legal_distinct_and_seed_independent(self):
        from rune_synergy import synergy_runes
        for name, factory in CHARACTER_FACTORIES.items():
            sets = ("thorns",) * 4
            choices = stat_shortlist(name, sets=sets)
            self.assertEqual(len(choices), 3)
            totals = set()
            for _, layout in choices:
                runes = [Rune("thorns", t) for t in layout]
                bonus = equip_runes(factory(), runes).bonuses
                totals.add(tuple(bonus.values()))
            self.assertEqual(len(totals), 3)
            self.assertEqual(synergy_runes(name, sets, 0), synergy_runes(name, sets, 19))

    def test_set_team_and_base_stat_inputs(self):
        from rune_synergy import allocation_scores
        kit, thorns, _ = map(dict, allocation_scores("logan", ("thorns",) * 4))
        _, amplify, _ = map(dict, allocation_scores("logan", ("amplify",) * 4))
        self.assertGreater(thorns["hp"], 0)
        self.assertGreater(amplify["attack"], 0)
        self.assertGreater(kit["hp"], 0)
        _, _, support = map(dict, allocation_scores("soul", (), ("soul", "dawn")))
        self.assertGreater(support["attack"], 0)
        with self.assertRaises(ValueError):
            stat_shortlist("soul", sets=("thorns",))
        with self.assertRaises(ValueError):
            allocation_scores("soul", (), ("dawn",))


if __name__ == "__main__":
    unittest.main()
