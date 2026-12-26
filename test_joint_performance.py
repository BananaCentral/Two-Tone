"""Regression tests for joint benchmark planning."""
import unittest
from unittest.mock import patch

import joint_performance as j
import hierarchical_performance as h


class JointPlanningTests(unittest.TestCase):
    def test_seed_schedules_are_disjoint_and_reproducible(self):
        discovery = j.matches(60, 0)
        final = j.matches(300, j.FINAL_START)
        self.assertEqual(discovery, j.matches(60, 0))
        self.assertFalse({s for s, _, _ in discovery} & {s for s, _, _ in final})
        self.assertEqual({p for _, _, p in final}, set(h.PROFILES))
        self.assertTrue(set(h.REFERENCE_FORMATIONS) <= {e for _, e, _ in final})
        self.assertTrue(set(h.PHASE1_LINEUPS) <= {e for _, e, _ in final})

    def test_initial_search_covers_all_teams_and_runes(self):
        layout = h.reference_layout()
        with patch.object(j, "stat_pool", return_value=(layout,)):
            candidates = j.initial_candidates("dylan")
            self.assertEqual(candidates, j.initial_candidates("dylan"))
        self.assertEqual(len({tuple(c["team"]) for c in candidates}), 120)
        self.assertEqual(len({tuple(c["sets"]) for c in candidates}), 36)
        self.assertTrue(all("dylan" in c["team"] for c in candidates))
        self.assertEqual(len({j.identity(c) for c in candidates}), len(candidates))

    def test_selection_uses_distinct_teams_and_exact_scores(self):
        layout = h.reference_layout()
        rows = []
        for others in list(__import__("itertools").combinations(
                [n for n in h.ROSTER if n != "dylan"], 3))[:6]:
            for wins in (10, 15):
                rows.append({"candidate": j.candidate(("dylan", *others),
                                                       j.rune_pool()[0], layout),
                             "wins": wins, "battles": 20})
        chosen = j.select_teams(rows)
        self.assertEqual(len(chosen), 5)
        self.assertEqual(len({tuple(r["candidate"]["team"]) for r in chosen}), 5)
        self.assertTrue(all(r["wins"] == 15 for r in chosen))


if __name__ == "__main__":
    unittest.main()
