import unittest
from unittest.mock import patch

from rating_report import PHASE1_LINEUPS
from rating_runner import TEST_PROFILES
from phase1_balance_benchmark import FULL_TEST_SEEDS, run_balance, view
from rune_benchmark import encounter_tier
from rune_shortlist_benchmark import _battle_batch, run_shortlist
from rune_synergy import recommend_team


class RuneShortlistBenchmarkTests(unittest.TestCase):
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
        self.assertEqual(FULL_TEST_SEEDS, tuple(range(20)))
        seen, joint = set(), set()
        def batch(job):
            team, loadouts, override, label, profile, seeds, cache = job
            seen.add(seeds)
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        def validate(job):
            joint.add(job[5])
            return job[0], len(job[5]), len(job[5])
        with patch("rune_shortlist_benchmark._battle_batch", side_effect=batch), \
             patch("rune_shortlist_benchmark._joint_batch", side_effect=validate):
            report = run_balance(workers=1, stat_count=1, max_formations=1)
        self.assertEqual(seen, {FULL_TEST_SEEDS[:10], FULL_TEST_SEEDS[10:]})
        self.assertEqual(joint, {FULL_TEST_SEEDS[10:]})
        self.assertFalse(set(report["selection_seeds"]) & set(report["scoring_seeds"]))
        self.assertGreater(report["candidate_battles"]["scoring"], 0)
        self.assertTrue(view(report, "character")["ratings"])
        self.assertTrue(view(report, "runes")["configurations"])
        self.assertTrue(report["joint_validation"]["teams"])
        for rating in report["character_ratings"].values():
            self.assertEqual(rating["overall_rating"], rating["win_rate"])

    def test_winner_is_chosen_without_scoring_results(self):
        team = ("dawn", "logan", "luna", "soul")
        builds = (("amplify",) * 4, ("recycle",) * 4)
        def battle(job):
            _, loadouts, override, label, _, seeds, _ = job
            won = int(loadouts["dawn"] == builds[seeds[0]])
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), won, 1
        with patch("rune_shortlist_benchmark.formation_contexts", return_value={"dawn": [team]}), \
             patch("rune_shortlist_benchmark.ranked_sets", return_value=builds), \
             patch("rune_shortlist_benchmark._battle_batch", side_effect=battle), \
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (team, 0, len(job[5]))):
            report = run_shortlist([0, 1], workers=1, stat_count=1)
        self.assertEqual(report["character_ratings"]["dawn"]["win_rate"], 0)
        self.assertEqual(report["character_ratings"]["dawn"]["winning_builds_by_team"][",".join(team)], builds[0])

    def test_only_selection_best_stats_are_reported_as_scored(self):
        def batch(job):
            team, loadouts, override, label, _, seeds, _ = job
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        with patch("rune_shortlist_benchmark._battle_batch", side_effect=batch), \
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (job[0], 0, len(job[5]))):
            report = run_shortlist([0, 1], workers=1, max_formations=1)
        self.assertLess(report["candidate_battles"]["scoring"], report["candidate_battles"]["selection"])
        for teams in report["candidate_results"].values():
            for rows in teams.values():
                self.assertTrue(rows[0]["scoring_evaluated"])
                for row in rows:
                    if not row["scoring_evaluated"]:
                        self.assertIsNone(row["overall_rating"])
