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

    def test_full_report_has_character_and_rune_ratings(self):
        def batch(job):
            from rune_benchmark import encounter_tier
            team, loadouts, override, label, profile, seeds, cache = job
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        with patch("rune_shortlist_benchmark._battle_batch", side_effect=batch), \
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (job[0], len(job[5]), len(job[5]))):
            report = run_balance([0, 1], workers=1, stat_count=1)
        character = view(report, "character")["ratings"]["dawn"]
        self.assertEqual(character["formation_count"], 5)
        self.assertEqual(character["win_rate"], 100)
        self.assertEqual(character["overall_rating"], 100)
        self.assertTrue(view(report, "runes")["configurations"])
