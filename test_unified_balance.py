import unittest
from dataclasses import replace
from unittest.mock import patch

from content_tags import CHARACTERS, formation_rank, suggest_teams
from phase1_balance_benchmark import formation_contexts, run_balance, view
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES


class UnifiedBalanceTests(unittest.TestCase):
    def test_unique_teams_and_future_cap(self):
        contexts = formation_contexts()
        self.assertEqual(set(contexts), set(CHARACTER_FACTORIES))
        for name, teams in contexts.items():
            self.assertEqual(len(teams), 4)
            self.assertEqual(len(set(teams)), 4)
            self.assertTrue(all(len(team) == 4 and name in team for team in teams))
        roster = {key: replace(CHARACTERS["dawn" if key in "abc" else "soul"], id=key)
                  for key in "abcdef"}
        with patch("phase1_balance_benchmark.CHARACTER_FACTORIES", dict.fromkeys(roster)), \
             patch("content_tags.CHARACTERS", roster):
            contexts = formation_contexts()
            ranked = suggest_teams(connected_only=True)
            self.assertTrue(all(len(teams) == 5 for teams in contexts.values()))
            for name, teams in contexts.items():
                expected = sorted((r for r in ranked if name in r["team"]),
                                  key=formation_rank)[:5]
                self.assertEqual(teams, [r["team"] for r in expected])

    def test_shared_baselines_and_separate_rune_scores(self):
        def combat(job):
            team, wearer, sets, label, profile, seeds = job
            return team, wearer, sets, label, 1, len(seeds), dict.fromkeys(team, 100 if wearer is None else 200)

        with patch("phase1_balance_benchmark._combat_batch", side_effect=combat) as battles, \
             patch("phase1_balance_benchmark._reference_batch", side_effect=lambda job: (job[0], 1000)):
            report = run_balance([0], workers=1)
        self.assertEqual(battles.call_count % (len(PHASE1_LINEUPS) * len(TEST_PROFILES)), 0)
        character = view(report, "character")["ratings"]["dawn"]
        self.assertEqual(character["formation_count"], 4)
        self.assertEqual(character["actual_hpi"], 100)
        self.assertEqual(character["win_rate"], 100)
        self.assertIn(character["best_rune"]["build"], view(report, "runes")["configurations"])
