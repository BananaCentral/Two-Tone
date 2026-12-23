import unittest

from balance_parameters import CHARACTER_STATS
from content_tags import (CHARACTERS, CATALOG, WEAKNESS_RESPONSES, suggest_teams,
                          weakness_coverage, validate_profiles)
from rune_synergy import allocation_synergies, affinity_links, stat_shortlist
from runes import BASE_VALUES, STAT_NAMES


class CharacterTraitTests(unittest.TestCase):
    def test_every_character_has_scoped_traits(self):
        self.assertTrue(validate_profiles())
        for name, profile in CHARACTERS.items():
            self.assertTrue(profile.strengths, name)
            self.assertTrue(profile.weaknesses, name)
            self.assertEqual(tuple(stat for stat, _ in profile.stat_traits), STAT_NAMES)
            self.assertLessEqual(profile.tags, CATALOG.keys())
            for stat, tags in profile.stat_traits:
                self.assertIn("stat." + stat, tags)
                value = CHARACTER_STATS[name][STAT_NAMES.index(stat)]
                baseline = BASE_VALUES[stat]
                self.assertEqual("strength.stat." + stat in tags, value * 100 >= baseline * 120)
                self.assertEqual("weakness.stat." + stat in tags, value * 100 <= baseline * 80)
        self.assertIn("buff.critical_chance", dict(CHARACTERS["dylan"].abilities)["basic"])

    def test_coverage_is_directed_and_deduplicated(self):
        team = ("dylan", "dawn", "shade", "logan")
        coverage = {(target, need): providers for target, need, providers in weakness_coverage(team)}
        self.assertEqual(coverage["dylan", "weakness.sp_demand"], ("dawn",))
        self.assertEqual(coverage["dylan", "weakness.proc_support"], ("shade",))
        self.assertEqual(coverage["dylan", "weakness.sustain"], ("logan", "shade"))
        self.assertNotIn(("shade", "weakness.ally_attacks"), {
            (target, need) for target, need, _ in weakness_coverage(("shade",))})
        for target, _, providers in weakness_coverage(team):
            self.assertNotIn(target, providers)
        row = next(r for r in suggest_teams(size=4) if r["team"] == tuple(sorted(team)))
        self.assertEqual(row["score"], len(row["links"]) + len(row["weakness_coverage"]))

    def test_allocations_use_covered_needs_and_rune_affinities(self):
        team = ("dylan", "dawn", "shade", "logan")
        links = dict(allocation_synergies("dylan", team=team))
        self.assertIn(("team_need", "logan", "weakness.sustain"), links["hp"])
        self.assertIn(("team_need", "shade", "weakness.sustain"), links["physical_defense"])
        self.assertIn(("shared_resource_need", "dylan"), affinity_links("dylan", team, "recycle"))
        self.assertEqual(len(stat_shortlist("dylan", sets=("thorns",) * 4, team=team)), 3)
        self.assertTrue(all(need in CATALOG for need in WEAKNESS_RESPONSES))


if __name__ == "__main__":
    unittest.main()
