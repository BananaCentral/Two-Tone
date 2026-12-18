import unittest

from content_tags import CHARACTERS, RUNES
from rune_synergy import AFFINITIES, affinity_links, ranked_sets, recommend_team, stat_layout, stat_preferences, stat_shortlist, synergy_runes
from runes import Rune, STAT_NAMES, equip_runes
from rating_report import CHARACTER_FACTORIES


class RuneSynergyTests(unittest.TestCase):
    def test_stat_shortlists_have_distinct_legal_totals(self):
        for name in CHARACTERS:
            candidates = stat_shortlist(name)
            self.assertEqual(len(candidates), 3)
            totals = set()
            for _, layout in candidates:
                self.assertEqual(len(layout), 4)
                bonus = dict.fromkeys(STAT_NAMES, 0)
                for main, subs in layout:
                    for stat, value in Rune("test", main, subs).bonuses().items():
                        bonus[stat] += value
                totals.add(tuple(bonus.values()))
            self.assertEqual(len(totals), 3)
            self.assertEqual(len(stat_shortlist(name, 1)), 1)
        with self.assertRaises(ValueError):
            stat_shortlist("logan", 4)

    def test_shortlist_contains_distinct_legal_builds(self):
        from content_tags import rune_compatibility
        from rune_synergy import recommend_sets
        team = ("dawn", "logan", "luna", "dylan")
        builds = ranked_sets("logan", team)
        self.assertEqual(len(builds), 5)
        self.assertEqual(len(set(builds)), 5)
        self.assertEqual(builds[0], recommend_sets("logan", team))
        self.assertTrue(all(rune_compatibility("logan", build) for build in builds))
        with self.assertRaises(ValueError):
            ranked_sets("logan", team, limit=0)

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

    def test_layout_responds_to_base_stats(self):
        from two_tone import Stats
        preferred = frozenset({"attack", "speed"})
        slow = stat_layout(Stats(100, 20, 4, 4, 10), preferred, 0)
        fast = stat_layout(Stats(100, 20, 4, 4, 40), preferred, 0)
        self.assertNotEqual(slow, fast)


if __name__ == "__main__":
    unittest.main()
