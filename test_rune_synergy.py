import unittest

from content_tags import CHARACTERS, RUNES, rune_compatibility
from rune_synergy import AFFINITIES, affinity_links, ranked_sets, shared_ranked_sets, recommend_team, stat_layout, stat_preferences, stat_shortlist, synergy_runes
from runes import Rune, STAT_NAMES, equip_runes
from rating_report import CHARACTER_FACTORIES


class RuneSynergyTests(unittest.TestCase):
    def test_shared_shortlist_is_legal_and_order_independent(self):
        from phase1_balance_benchmark import formation_contexts
        contexts = formation_contexts()
        for name, teams in contexts.items():
            builds = shared_ranked_sets(name, teams)
            self.assertEqual(builds, shared_ranked_sets(name, list(reversed(teams)) + teams))
            self.assertEqual(len(set(builds)), 10)
            self.assertEqual(sum(b[0] == b[2] for b in builds), 5)
            self.assertTrue(all(rune_compatibility(name, b) for b in builds))
        with self.assertRaises(ValueError):
            shared_ranked_sets("logan", [])
        with self.assertRaises(ValueError):
            shared_ranked_sets("logan", [("dawn", "soul", "luna", "dylan")])
        with self.assertRaises(ValueError):
            shared_ranked_sets("logan", contexts["logan"], limit=0)

    def test_logan_thorns_unity_is_covered_in_current_formations(self):
        from phase1_balance_benchmark import formation_contexts
        for team in formation_contexts()["logan"]:
            self.assertIn(("thorns", "thorns", "unity", "unity"),
                          ranked_sets("logan", team, limit=5, separate=True))

    def test_separate_shortlists_keep_five_of_each_when_available(self):
        team = ("dawn", "logan", "luna", "soul")
        for name in team:
            builds = ranked_sets(name, team, limit=5, separate=True)
            self.assertEqual(len(builds), len(set(builds)))
            self.assertEqual(sum(build[0] == build[2] for build in builds), 5)
            self.assertEqual(sum(build[0] != build[2] for build in builds), 5)

    def test_stat_shortlists_have_distinct_legal_totals(self):
        for name in CHARACTERS:
            candidates = stat_shortlist(name)
            self.assertEqual(len(candidates), 3)
            totals = set()
            for _, layout in candidates:
                self.assertEqual(len(layout), 4)
                bonus = dict.fromkeys(STAT_NAMES, 0)
                for triple in layout:
                    for stat, value in Rune("test", triple).bonuses().items():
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

    def test_every_eligible_rune_has_a_matching_affinity(self):
        from content_tags import rune_compatibility
        team = tuple(CHARACTERS)
        for name in CHARACTERS:
            for rune in RUNES:
                if rune_compatibility(name, [rune] * 4):
                    with self.subTest(character=name, rune=rune):
                        self.assertTrue(affinity_links(name, team, rune))

    def test_logan_recommends_thorns_for_shield_taunt_and_vitality(self):
        team = ("logan", "dawn", "luna", "soul")
        self.assertEqual(recommend_team(team)["logan"], ("thorns",) * 4)

    def test_stats_follow_kit_and_remain_legal(self):
        self.assertEqual(stat_preferences("logan"), {"hp", "speed"})
        self.assertEqual(stat_preferences("soul"), {"attack", "speed", "critical_chance"})
        self.assertEqual(stat_preferences("dawn"), {"hp", "speed"})
        for name in CHARACTERS:
            for seed in range(5):
                first = synergy_runes(name, ("amplify",) * 4, seed)
                mixed = synergy_runes(name, ("amplify", "amplify", "dark_matter", "dark_matter"), seed)
                self.assertEqual([r.stats for r in first],
                                 [r.stats for r in mixed])
                for rune in first:
                    self.assertEqual(len(set(rune.stats)), 3)
                self.assertEqual(equip_runes(CHARACTER_FACTORIES[name](), first).unit.rune_set_strengths,
                                 (("amplify", 100),))

    def test_team_can_change_affinity(self):
        alone = affinity_links("soul", ("soul", "dylan", "luna", "lily"), "amplify")
        with_dawn = affinity_links("soul", ("soul", "dawn", "luna", "lily"), "amplify")
        self.assertGreater(len(with_dawn), len(alone))

    def test_thorns_recognizes_logans_self_shield_and_taunt(self):
        team = ("logan", "soul", "dylan", "luna")
        logan = affinity_links("logan", team, "thorns")
        self.assertIn(("self_shield", "logan"), logan)
        self.assertIn(("taunt_reflect", "logan"), logan)
        self.assertIn(("vitality_shield", "logan"), logan)
        self.assertIn(("self_siphon", "logan"), logan)
        self.assertNotIn(("shield_support", "team"), logan)
        soul = affinity_links("soul", team, "thorns")
        self.assertNotIn(("self_shield", "soul"), soul)
        self.assertNotIn(("taunt_reflect", "soul"), soul)
        self.assertNotIn(("vitality_shield", "soul"), soul)
        self.assertIn(("shield_support", "team"), soul)

    def test_layout_prioritizes_kit_stats(self):
        from two_tone import Stats
        preferred = frozenset({"attack", "speed"})
        for rotation in range(5):
            layout = stat_layout(Stats(100, 20, 4, 4, 20), preferred, rotation)
            self.assertTrue(all(preferred <= set(triple) for triple in layout))


if __name__ == "__main__":
    unittest.main()
