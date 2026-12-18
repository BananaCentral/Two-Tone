import unittest
from dataclasses import replace
from unittest.mock import patch

from content_tags import CHARACTERS, formation_rank, suggest_teams
from phase1_balance_benchmark import formation_contexts, run_recommended_balance, view
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES


class UnifiedBalanceTests(unittest.TestCase):
    def test_unique_teams_and_future_cap(self):
        contexts = formation_contexts()
        self.assertEqual(set(contexts), set(CHARACTER_FACTORIES))
        for name, teams in contexts.items():
            self.assertEqual(len(teams), 5)
            self.assertEqual(len(set(teams)), 5)
            self.assertTrue(all(len(team) == 4 and name in team for team in teams))
        roster = {key: replace(CHARACTERS["dawn" if key in "abc" else "soul"], id=key)
                  for key in "abcdef"}
        with patch("phase1_balance_benchmark.CHARACTER_FACTORIES", dict.fromkeys(roster)), \
             patch("content_tags.CHARACTERS", roster):
            contexts = formation_contexts()
            self.assertTrue(all(len(teams) == 5 for teams in contexts.values()))
            for name, teams in contexts.items():
                self.assertEqual(len(set(teams)), 5)
                self.assertTrue(all(name in team for team in teams))
            self.assertEqual(contexts, formation_contexts())

    def test_real_formations_share_exposure(self):
        contexts = formation_contexts()
        teams = {team for group in contexts.values() for team in group}
        self.assertTrue(all(any(name not in team for team in teams) for name in contexts))

    def test_shared_baselines_and_separate_rune_scores(self):
        def combat(job, **kwargs):
            team, loadouts, label, profile, seeds = job
            return team, loadouts, label, len(seeds), len(seeds), dict.fromkeys(team, 100)

        with patch("phase1_balance_benchmark._synergy_batch", side_effect=combat) as battles, \
             patch("phase1_balance_benchmark._reference_batch", side_effect=lambda job, **kw: (job[0], 1000)):
            report = run_recommended_balance([0], workers=1)
        self.assertEqual(battles.call_count % (len(PHASE1_LINEUPS) * len(TEST_PROFILES)), 0)
        character = view(report, "character")["ratings"]["dawn"]
        self.assertEqual(character["formation_count"], 5)
        self.assertEqual(character["actual_hpi"], 100)
        self.assertEqual(character["win_rate"], 100)
        self.assertIn(character["best_rune"]["build"], view(report, "runes")["configurations"])
