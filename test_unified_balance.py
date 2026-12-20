import unittest
from collections import Counter
from itertools import combinations
from dataclasses import replace
from unittest.mock import patch

from content_tags import CHARACTERS, formation_rank, suggest_teams
from phase1_balance_benchmark import _optimal_pool, formation_contexts, run_balance, view
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES


class UnifiedBalanceTests(unittest.TestCase):
    def test_unique_teams_and_future_cap(self):
        contexts = formation_contexts()
        self.assertEqual(set(contexts), set(CHARACTER_FACTORIES))
        for name, teams in contexts.items():
            self.assertIn(len(teams), (5, 6))
            self.assertEqual(len(set(teams)), len(teams))
            self.assertTrue(all(len(team) == 4 and name in team for team in teams))
        roster = {key: replace(CHARACTERS["dawn" if key in "abc" else "soul"], id=key)
                  for key in "abcdef"}
        with patch("phase1_balance_benchmark.CHARACTER_FACTORIES", dict.fromkeys(roster)), \
             patch("content_tags.CHARACTERS", roster):
            contexts = formation_contexts()
            self.assertTrue(all(len(teams) in (5, 6) for teams in contexts.values()))
            for name, teams in contexts.items():
                self.assertEqual(len(set(teams)), len(teams))
                self.assertTrue(all(name in team for team in teams))
            self.assertEqual(contexts, formation_contexts())

    def test_shared_pool_rates_every_appearance(self):
        contexts = formation_contexts()
        teams = {team for group in contexts.values() for team in group}
        from math import ceil
        self.assertEqual(len(teams), ceil(5 * len(contexts) / 4))
        appearances = Counter(name for team in teams for name in team)
        self.assertEqual(set(appearances), set(contexts))
        self.assertTrue(all(5 <= count <= 6 for count in appearances.values()))
        for name, group in contexts.items():
            self.assertEqual(set(group), {team for team in teams if name in team})

    def test_pool_maximizes_total_synergy_under_appearance_limits(self):
        roster = tuple("abcde")
        ranked = tuple((team, i % 4) for i, team in enumerate(combinations(roster, 4)))
        pool = _optimal_pool(roster, ranked, 1)
        scores = dict(ranked)
        feasible = [pair for pair in combinations(scores, 2)
                    if set().union(*map(set, pair)) == set(roster)]
        self.assertEqual(sum(scores[t] for t in pool),
                         max(sum(scores[t] for t in pair) for pair in feasible))

    def test_full_report_has_character_and_rune_ratings(self):
        def batch(job):
            from rune_benchmark import encounter_tier
            team, loadouts, override, label, profile, seeds, cache = job
            return team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]), len(seeds), len(seeds)
        with patch("benchmark_batches.execute_phase", side_effect=lambda pool, jobs, cache, **kw: [batch(job) for job in jobs]):
            report = run_balance([0, 1], workers=1, stat_count=1)
        character = view(report, "character")["ratings"]["dawn"]
        self.assertEqual(character["formation_count"], len(formation_contexts()["dawn"]))
        self.assertEqual(character["win_rate"], 100)
        self.assertEqual(character["win_rate"], 100)
        self.assertGreaterEqual(character["rank"], 1)
        self.assertTrue(view(report, "runes")["ratings"])
