import unittest

from content_tags import CHARACTERS, RUNES
from rune_synergy import AFFINITIES, affinity_links, recommend_team, stat_preferences, synergy_runes
from runes import equip_runes
from rating_report import CHARACTER_FACTORIES


class RuneSynergyTests(unittest.TestCase):
    def test_rules_cover_sets_and_recommend_legal_loadouts(self):
        self.assertEqual(set(AFFINITIES), set(RUNES))
        team = ("dawn", "soul", "logan", "lily")
        loadouts = recommend_team(team)
        self.assertEqual(set(loadouts), set(team))
        for name, sets in loadouts.items():
            self.assertEqual(len(sets), 4)
            self.assertLessEqual(len(set(sets)), 2)
            self.assertTrue(all(sets.count(s) in (2, 4) for s in sets))
            self.assertTrue(all(affinity_links(name, team, s) for s in sets))
        self.assertEqual(loadouts, recommend_team(tuple(reversed(team))))

    def test_stats_follow_kit_and_remain_legal(self):
        self.assertEqual(stat_preferences("logan"), {"hp", "speed"})
        self.assertEqual(stat_preferences("soul"), {"attack", "speed"})
        self.assertEqual(stat_preferences("dawn"), {"hp", "speed"})
        for name in CHARACTERS:
            for seed in range(5):
                first = synergy_runes(name, ("amplify",) * 4, seed)
                mixed = synergy_runes(name, ("amplify", "amplify", "dark_matter", "dark_matter"), seed)
                self.assertEqual([(r.main_stat, r.sub_stats) for r in first],
                                 [(r.main_stat, r.sub_stats) for r in mixed])
                for rune in first:
                    self.assertEqual(len({rune.main_stat, *rune.sub_stats}), 3)
                self.assertEqual(equip_runes(CHARACTER_FACTORIES[name](), first).unit.rune_set_strengths,
                                 (("amplify", 100),))

    def test_team_can_change_affinity(self):
        alone = affinity_links("soul", ("soul", "dylan", "luna", "lily"), "amplify")
        with_dawn = affinity_links("soul", ("soul", "dawn", "luna", "lily"), "amplify")
        self.assertGreater(len(with_dawn), len(alone))


if __name__ == "__main__":
    unittest.main()
