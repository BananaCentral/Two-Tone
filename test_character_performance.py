import unittest
from unittest.mock import patch

from phase1_balance_benchmark import formation_contexts, run_balance, view
from rating_report import PHASE1_LINEUPS, with_best_full_runes
from encounters import encounter_tier
from rune_synergy import recommend_team, shared_ranked_sets


class CharacterPerformanceTests(unittest.TestCase):
    def test_only_full_sets_in_shared_shortlist_and_team_defaults(self):
        for name, teams in formation_contexts().items():
            builds = shared_ranked_sets(name, teams, include_mixed=False)
            self.assertTrue(builds)
            self.assertLessEqual(len(builds), 5)
            self.assertTrue(all(len(set(build)) == 1 for build in builds))
            for team in teams:
                self.assertTrue(all(len(set(build)) == 1 for build in
                                    recommend_team(team, include_mixed=False).values()))

    def test_character_test_never_schedules_mixed_loadouts(self):
        def batch(job):
            team, loadouts, _, label, _, seeds, _ = job
            self.assertTrue(all(len(set(build)) == 1 for build in loadouts.values()))
            return team, loadouts, job[2], encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)

        with patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [batch(job) for job in jobs]):
            report = run_balance([0, 1], workers=1, stat_count=1, max_formations=1,
                                 full_sets_only=True)
        self.assertEqual(report["test_type"], "character_performance")
        self.assertTrue(report["character_ratings"])
        output = view(report, "character")["ratings"]
        for row in output.values():
            self.assertIsNotNone(row["best_rune_set"])
            self.assertIsNotNone(row["best_rune_win_rate"])
        for teams in report["candidate_results"].values():
            for rows in teams.values():
                self.assertTrue(all(len(set(row["sets"])) == 1 for row in rows))

    def test_best_rune_uses_scored_full_sets_and_stable_ties(self):
        ratings = {"angel": {"win_rate": 80}}
        runes = {
            "mixed": {"wearer": "angel", "sets": ["a", "a", "b", "b"],
                      "wins": 10, "battles": 10, "win_rate": 100},
            "b": {"wearer": "angel", "sets": ["b"] * 4,
                  "wins": 9, "battles": 10, "win_rate": 90},
            "a": {"wearer": "angel", "sets": ["a"] * 4,
                  "wins": 18, "battles": 20, "win_rate": 90},
        }
        row = with_best_full_runes(ratings, runes)["angel"]
        self.assertEqual((row["best_rune_set"], row["best_rune_win_rate"]), ("a", 90))


if __name__ == "__main__":
    unittest.main()
