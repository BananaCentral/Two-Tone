import unittest
from unittest.mock import patch

from rating_report import PHASE1_LINEUPS
from rating_runner import TEST_PROFILES
from phase1_balance_benchmark import FULL_TEST_SEEDS, run_balance, view
from rune_benchmark import encounter_tier
from rune_shortlist_benchmark import _battle_batch, run_shortlist
from rune_synergy import recommend_team


class RuneShortlistBenchmarkTests(unittest.TestCase):
    def test_each_character_tests_the_same_builds_on_every_formation(self):
        def batch(job):
            team, loadouts, override, label, profile, seeds, cache = job
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)

        with patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [batch(job) for job in jobs]):
            report = run_shortlist([0, 1], workers=1, stat_count=1)
        for name, formations in report["candidate_results"].items():
            build_sets = [{tuple(row["sets"]) for row in rows} for rows in formations.values()]
            self.assertTrue(all(builds == build_sets[0] for builds in build_sets))
            # Some kits cannot activate every set, so their full shortlist
            # can contain fewer than the configured seven builds.
            from content_tags import RUNES, rune_compatibility
            from math import comb
            compatible = sum(bool(rune_compatibility(name, [r] * 4)) for r in RUNES)
            self.assertEqual(len(build_sets[0]), min(7, compatible) + min(7, comb(compatible, 2)))
        for build in report["rune_results"]["ratings"].values():
            self.assertEqual(build["team_count"], len(report["formations"][build["wearer"]]))

    def test_worker_aggregates_seed_results(self):
        team = ("dawn", "logan", "luna", "soul")
        def battle(allies, enemies, profile, *, seed, outcome_only):
            self.assertTrue(outcome_only)
            return {"outcome": "ally_victory" if seed == 0 else "enemy_victory"}
        with patch("rune_shortlist_benchmark.run_weighted_battle", side_effect=battle):
            actual, _, _, _, wins, count = _battle_batch(
                (team, recommend_team(team), None, next(iter(PHASE1_LINEUPS)),
                 next(iter(TEST_PROFILES)), (0, 1), None))
        self.assertEqual(actual, team)
        self.assertEqual((wins, count), (1, 2))

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            run_shortlist([], workers=1)
        with self.assertRaises(ValueError):
            run_shortlist([0], workers=1, stat_count=4)

    def test_selection_and_scoring_are_disjoint(self):
        self.assertEqual(FULL_TEST_SEEDS, tuple(range(100)))
        seen = set()
        def batch(job):
            team, loadouts, override, label, profile, seeds, cache = job
            seen.add(seeds)
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        with patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [batch(job) for job in jobs]):
            report = run_balance(workers=1, stat_count=1, max_formations=1)
        self.assertEqual(seen, {FULL_TEST_SEEDS[:len(FULL_TEST_SEEDS)//2], FULL_TEST_SEEDS[len(FULL_TEST_SEEDS)//2:]})
        self.assertFalse(set(report["selection_seeds"]) & set(report["scoring_seeds"]))
        self.assertGreater(report["candidate_battles"]["scoring"], 0)
        self.assertTrue(view(report, "character")["ratings"])
        self.assertTrue(view(report, "runes")["ratings"])
        self.assertNotIn("joint_validation", report)
        for rating in report["character_ratings"].values():
            self.assertEqual(rating["overall_rating"], rating["win_rate"])

    def test_winner_is_chosen_without_scoring_results(self):
        team = ("dawn", "logan", "luna", "soul")
        builds = (("amplify",) * 4, ("recycle",) * 4)
        def battle(job):
            _, loadouts, override, label, _, seeds, _ = job
            won = int(loadouts["dawn"] == builds[seeds[0]])
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), won, 1
        with patch("rune_shortlist_benchmark.cached_formation_contexts", return_value={"dawn": [team]}), \
             patch("rune_shortlist_benchmark.shared_ranked_sets", return_value=builds), \
             patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [battle(job) for job in jobs]):
            report = run_shortlist([0, 1], workers=1, stat_count=1)
        self.assertEqual(report["character_ratings"]["dawn"]["win_rate"], 0)
        self.assertEqual(report["character_ratings"]["dawn"]["winning_builds_by_team"][",".join(team)], builds[0])

    def test_published_order_uses_scoring_rate_without_changing_selection(self):
        team = ("dawn", "logan", "luna", "soul")
        builds = (("amplify",) * 4, ("recycle",) * 4)
        def battle(job):
            _, loadouts, override, label, _, seeds, _ = job
            first = loadouts["dawn"] == builds[0]
            wins = int(first if seeds[0] == 0 else not first)
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), wins, 1
        with patch("rune_shortlist_benchmark.cached_formation_contexts", return_value={"dawn": [team]}), \
             patch("rune_shortlist_benchmark.shared_ranked_sets", return_value=builds), \
             patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [battle(job) for job in jobs]):
            report = run_shortlist([0, 1], workers=1, stat_count=1)
        rows = report["candidate_results"]["dawn"][",".join(team)]
        self.assertEqual([r["win_rate"] for r in rows], [100, 0])
        self.assertFalse(rows[0]["selected_for_formation"])
        self.assertTrue(rows[1]["selected_for_formation"])
        self.assertEqual(list(report["rune_results"]["configurations"]), ["dawn.recycle", "dawn.amplify"])

    def test_character_view_shows_ranked_overall_win_rates(self):
        report = {"scoring_seeds": [1], "character_ratings": {
            "dawn": {"win_rate": 50, "wins": 5, "battles": 10},
            "logan": {"win_rate": 80, "wins": 8, "battles": 10}}}
        ratings = view(report, "character")["ratings"]
        self.assertEqual(list(ratings), ["logan", "dawn"])
        self.assertEqual(ratings["logan"]["rank"], 1)
        self.assertEqual(ratings["logan"]["win_rate"], 80)

    def test_rune_ratings_use_all_encounters(self):
        from rune_shortlist_benchmark import rune_configurations_by_win_rate, rune_rating_table
        configs = {
            "a": {"wearer": "a", "sets": ["amplify"] * 4, "team_count": 1,
                  "elite_boss_win_percent": 100, "tiers": {
                      "grunt": {"wins": 0, "battles": 10},
                      "elite": {"wins": 10, "battles": 10},
                      "boss": {"wins": 10, "battles": 10}}},
            "b": {"wearer": "b", "sets": ["recycle"] * 4, "team_count": 1,
                  "elite_boss_win_percent": 80, "tiers": {
                      "grunt": {"wins": 10, "battles": 10},
                      "elite": {"wins": 8, "battles": 10},
                      "boss": {"wins": 8, "battles": 10}}}}
        normalized = rune_configurations_by_win_rate(configs)
        ratings = rune_rating_table(normalized)
        self.assertEqual(list(ratings), ["b", "a"])
        self.assertEqual(ratings["b"]["win_rate"], 86.67)
        self.assertNotIn("elite_boss_win_percent", normalized["b"])
        self.assertNotIn("tiers", normalized["b"])

    def test_only_selection_best_stats_are_reported_as_scored(self):
        def batch(job):
            team, loadouts, override, label, _, seeds, _ = job
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        with patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [batch(job) for job in jobs]):
            report = run_shortlist([0, 1], workers=1, max_formations=1)
        self.assertLess(report["candidate_battles"]["scoring"], report["candidate_battles"]["selection"])
        for teams in report["candidate_results"].values():
            for rows in teams.values():
                self.assertTrue(rows[0]["scoring_evaluated"])
                for row in rows:
                    if not row["scoring_evaluated"]:
                        self.assertIsNone(row["overall_rating"])
