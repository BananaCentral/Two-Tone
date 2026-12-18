import unittest
from fractions import Fraction

from rating_report import PHASE1_LINEUPS, aggregate_team_ratings, evaluate_team, rank_ratings
from two_tone import dawn_spec, dylan_spec, luna_spec, soul_spec


class RatingReportTests(unittest.TestCase):
    def test_expanded_lineup_coverage(self):
        self.assertEqual(len(PHASE1_LINEUPS), 9)
        self.assertEqual(sum(len(v) == 5 for v in PHASE1_LINEUPS.values()), 3)
        self.assertEqual(sum("tiger" in v and "unicorn" in v for v in PHASE1_LINEUPS.values()), 3)
        self.assertEqual(sum("bear" in v for v in PHASE1_LINEUPS.values()), 3)
        for lineup in PHASE1_LINEUPS.values():
            if len(lineup) == 5:
                continue
            self.assertEqual(len(lineup), 4)
            self.assertEqual(sum(x in ("tiger", "unicorn") for x in lineup),
                             1 if "bear" in lineup else 2)
            self.assertEqual(sum(x in ("monkey", "goblin", "slime") for x in lineup), 2)

    def test_ratings_are_sorted_by_win_rate(self):
        rows = {"z": {"win_rate": 20}, "b": {"win_rate": 90},
                "a": {"win_rate": 90}, "missing": {"win_rate": None}}
        self.assertEqual(list(rank_ratings(rows)), ["a", "b", "z", "missing"])

    def test_team_contexts_have_equal_weight(self):
        teams = [
            {"team_ids": ["a", "b"], "ratings": {"a": {"win_rate": 80}, "b": {"win_rate": 80}}},
            {"team_ids": ["a", "c"], "ratings": {"a": {"win_rate": 20}, "c": {"win_rate": 20}}},
        ]
        for team in teams:
            team["benchmark"] = {"test": True}
        result = aggregate_team_ratings(teams)
        self.assertEqual(result["a"]["win_rate"], 50)
        self.assertEqual(result["a"]["overall_rating"], 50)
        self.assertEqual(result["a"]["team_contexts"], 2)
        with self.assertRaises(ValueError):
            aggregate_team_ratings([teams[0], teams[0]])

    def test_small_benchmark_is_reproducible(self):
        team = [soul_spec(), dawn_spec(), dylan_spec(), luna_spec()]
        lineups = {"monkeys": ("monkey",) * 5}
        first = evaluate_team(team, lineups, range(2))
        self.assertEqual(first, evaluate_team(team, lineups, range(2)))
        combined = aggregate_team_ratings([first])
        for uid, row in first["ratings"].items():
            self.assertEqual(combined[uid]["overall_rating"], row["overall_rating"])
            self.assertEqual(combined[uid]["win_rate"], row["win_rate"])


if __name__ == "__main__":
    unittest.main()
