import unittest
from unittest.mock import patch

from rating_report import PHASE1_LINEUPS
from rating_runner import TEST_PROFILES
from phase1_balance_benchmark import run_balance, view
from rune_shortlist_benchmark import _battle_batch, run_shortlist
from rune_synergy import recommend_team


class RuneShortlistBenchmarkTests(unittest.TestCase):
    def test_worker_aggregates_seed_results(self):
        team = ("dawn", "logan", "luna", "soul")
        loadouts = recommend_team(team)

        def battle(allies, enemies, profile, *, seed, fast_attribution):
            self.assertTrue(fast_attribution)
            return {"outcome": "ally_victory" if seed == 0 else "enemy_victory",
                    "hpi_attribution": {"hpi_by_actor": dict.fromkeys(team, seed + 1)}}

        with patch("rune_shortlist_benchmark.run_weighted_battle", side_effect=battle):
            actual_team, _, _, _, wins, count, hpi = _battle_batch(
                (team, loadouts, None, next(iter(PHASE1_LINEUPS)),
                 next(iter(TEST_PROFILES)), (0, 1), None))
        self.assertEqual(actual_team, team)
        self.assertEqual((wins, count), (1, 2))
        self.assertEqual(hpi, dict.fromkeys(team, 3))

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            run_shortlist([], workers=1)
        with self.assertRaises(ValueError):
            run_shortlist([0], workers=1, stat_count=4)

    def test_full_run_returns_both_views_from_shared_battles(self):
        def batch(job):
            team, loadouts, override, label, profile, seeds, cache = job
            from rune_benchmark import encounter_tier
            return (team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]),
                    len(seeds), len(seeds), dict.fromkeys(team, 100 * len(seeds)))

        with patch("rune_shortlist_benchmark._battle_batch", side_effect=batch) as battles, \
             patch("rune_shortlist_benchmark._reference_batch", side_effect=lambda job, **kw: (job[0], 1000)):
            report = run_balance([0], workers=1)
        self.assertTrue(view(report, "character")["ratings"])
        configs = view(report, "runes")["configurations"]
        self.assertTrue(configs)
        self.assertTrue(all(c["elite_boss_win_percent"] == 100 for c in configs.values()))
        self.assertEqual(battles.call_count, report["scored_battles"])
