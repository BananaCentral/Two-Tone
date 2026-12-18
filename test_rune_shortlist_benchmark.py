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
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (job[0], len(job[5]), len(job[5]),
                                            dict.fromkeys(job[0], 100 * len(job[5])))), \
             patch("rune_shortlist_benchmark._reference_batch", side_effect=lambda job, **kw: (job[0], 1000)):
            report = run_balance([0, 1], workers=1)
        self.assertTrue(view(report, "character")["ratings"])
        configs = view(report, "runes")["configurations"]
        self.assertTrue(configs)
        self.assertTrue(all(c["elite_boss_win_percent"] == 100 for c in configs.values()))
        self.assertEqual(battles.call_count, report["scored_battles"])
        self.assertTrue(report["joint_validation"]["teams"])

    def test_selection_and_scoring_use_disjoint_seeds(self):
        from phase1_balance_benchmark import FULL_TEST_SEEDS
        self.assertEqual(FULL_TEST_SEEDS, tuple(range(10)))
        seen, joint = [], []
        def battle(job):
            from rune_benchmark import encounter_tier
            team, loadouts, override, label, profile, seeds, cache = job
            seen.append(seeds)
            return (team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]),
                    len(seeds), len(seeds), dict.fromkeys(team, 0))
        def validate(job):
            joint.append(job[5])
            return job[0], len(job[5]), len(job[5]), dict.fromkeys(job[0], 0)
        with patch("rune_shortlist_benchmark._battle_batch", side_effect=battle), \
             patch("rune_shortlist_benchmark._joint_batch", side_effect=validate), \
             patch("rune_shortlist_benchmark._reference_batch", return_value=("reference", 1000)):
            report = run_shortlist(workers=1, stat_count=1, max_formations=1)
        self.assertEqual(set(seen), {FULL_TEST_SEEDS[:5], FULL_TEST_SEEDS[5:]})
        self.assertEqual(set(joint), {FULL_TEST_SEEDS[5:]})
        self.assertEqual(report["selection_seeds"], FULL_TEST_SEEDS[:5])
        self.assertEqual(report["scoring_seeds"], FULL_TEST_SEEDS[5:])

    def test_winner_is_chosen_without_scoring_results(self):
        team = ("dawn", "logan", "luna", "soul")
        builds = (("amplify",) * 4, ("recycle",) * 4)
        def battle(job):
            from rune_benchmark import encounter_tier
            _, loadouts, override, label, _, seeds, _ = job
            won = int(loadouts["dawn"] == builds[seeds[0]])
            return (team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]),
                    won, 1, dict.fromkeys(team, 0))
        with patch("rune_shortlist_benchmark.formation_contexts", return_value={"dawn": [team]}), \
             patch("rune_shortlist_benchmark.ranked_sets", return_value=builds), \
             patch("rune_shortlist_benchmark._battle_batch", side_effect=battle), \
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (team, 0, len(job[5]), dict.fromkeys(team, 0))), \
             patch("rune_shortlist_benchmark._reference_batch", return_value=("reference", 1000)):
            report = run_shortlist([0, 1], workers=1, stat_count=1)
        self.assertEqual(report["character_ratings"]["dawn"]["win_rate"], 0)
        self.assertEqual(report["character_ratings"]["dawn"]["winning_builds_by_team"][",".join(team)],
                         builds[0])

    def test_only_selection_best_stats_need_scoring_battles(self):
        def battle(job):
            from rune_benchmark import encounter_tier
            team, loadouts, override, label, _, seeds, _ = job
            return (team, loadouts, override, encounter_tier(PHASE1_LINEUPS[label]),
                    len(seeds), len(seeds), dict.fromkeys(team, 0))
        with patch("rune_shortlist_benchmark._battle_batch", side_effect=battle), \
             patch("rune_shortlist_benchmark._joint_batch",
                   side_effect=lambda job: (job[0], 0, len(job[5]), dict.fromkeys(job[0], 0))), \
             patch("rune_shortlist_benchmark._reference_batch", return_value=("reference", 1000)):
            report = run_shortlist([0, 1], workers=1, max_formations=1)
        self.assertLess(report["candidate_battles"]["scoring"],
                        report["candidate_battles"]["selection"])
        for teams in report["candidate_results"].values():
            for rows in teams.values():
                self.assertTrue(rows[0]["scoring_evaluated"])
                for row in rows:
                    self.assertIn("selection_metrics", row)
                    if not row["scoring_evaluated"]:
                        self.assertIsNone(row["overall_rating"])
