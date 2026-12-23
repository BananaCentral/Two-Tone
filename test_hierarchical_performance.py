"""Contract tests for versioned, win-rate-driven discovery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hierarchical_performance as h


class HierarchyTests(unittest.TestCase):
    def test_builds_and_constructed_allocations_are_legal(self):
        self.assertEqual(len(list(h.builds())), 36)
        for amounts in h.product(range(6), repeat=6):
            if sum(amounts) != 20:
                continue
            layout = h.layout_for_amounts(amounts)
            self.assertIsNotNone(layout)
            self.assertEqual(len({p[0] for p in layout}), 4)
            self.assertTrue(all(len(set(p)) == 4 for p in layout))
            expected = tuple(h.stat_bonus(s, n) * (4 if s == "critical_chance" else 1)
                             for s, n in zip(h.STATS, amounts))
            self.assertEqual(h.layout_totals(layout), expected)

    def test_reference_is_unequipped_and_stat_discovery_is_neutral(self):
        store = h.Store(None)
        seen = []
        def fake(job):
            config, matches = job
            seen.append(config)
            self.assertEqual(len(matches), 5)
            return 4
        try:
            with patch.object(h, "simulate_job", side_effect=fake):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    result = runner.discover("stats", "logan")
            self.assertEqual(result["candidate_count"], 5)
            self.assertEqual(len(result["stat_amount_results"]), 36)
            self.assertEqual(result["stat_recommendations"]["hp"]["best_units"], list(range(6)))
            self.assertEqual(len(seen), 62)
            self.assertTrue(all(r["battles"] == 10 for r in result["stat_amount_results"]))
            for config in seen:
                for name, sets, layout in config:
                    self.assertFalse(layout)
                    if sets:
                        self.assertEqual(name, "logan")
                        self.assertEqual(sets[0], "probe")
            self.assertEqual(len(store.rows(result["key"], 5)), 5)
        finally:
            store.close()

    def test_allocation_ranking_uses_isolated_results_and_budget(self):
        rows = [{"candidate": {"stat": stat, "units": n},
                 "wins": n if stat == "hp" else 0, "battles": 5}
                for stat in h.STATS for n in range(6)]
        plans = h.recommend_allocations(rows)
        self.assertEqual(plans[0]["candidate"]["units"]["hp"], 5)
        self.assertEqual(plans[0]["estimated_score"], 10)
        for plan in plans:
            self.assertEqual(sum(plan["candidate"]["units"].values()), 20)
            self.assertNotIn("win_rate", plan)

    def test_tiebreak_extends_entire_cutoff_group_only(self):
        store = h.Store(None)
        initial = [5, 4, 4, 4, 4, 4, 3, 2]
        names = h.ROSTER[:8]
        calls = []
        def fake(job):
            config, matches = job
            i = names.index(config[0][0])
            calls.append((i, matches[0][0]))
            return initial[i] if matches[0][0] == 0 else i % 5
        try:
            with patch.object(h, "simulate_job", side_effect=fake):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    result = runner.discovery_stage("test", names[0], {},
                        [(n, ((n, (), ()),)) for n in names])
            self.assertEqual({i for i, start in calls if start == 5}, set(range(1, 6)))
            self.assertEqual(result["top"][0]["candidate"], names[0])
            self.assertEqual(result["top"][0]["battles"], 5)
            self.assertEqual(result["top"][1]["battles"], 10)
            self.assertEqual(result["top"][1]["candidate"], names[4])
        finally:
            store.close()

    def test_teammates_and_runes_are_not_tag_filtered(self):
        store = h.Store(None)
        try:
            with patch.object(h, "simulate_job", return_value=5):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    self.assertEqual(runner.discover("teammates", "soul")["candidate_count"], 84)
                    self.assertEqual(runner.discover("runes", "soul")["candidate_count"], 36)
        finally:
            store.close()

    def test_reuse_and_version_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.sqlite3"
            with patch.object(h, "simulate_job", return_value=3) as run:
                for version, expected_hits in ((1, 0), (1, 3), (2, 0)):
                    store = h.Store(path)
                    try:
                        with h.Hierarchy(store, version={"test": version}) as runner:
                            result = runner.discover("runes", "soul")
                        self.assertEqual(store.stage_hits, expected_hits)
                        self.assertEqual(result["top"][0]["win_rate"], 60)
                    finally:
                        store.close()
                self.assertEqual(run.call_count, 144)

    def test_top_five_cross_product_and_matched_rune_contexts(self):
        store = h.Store(None)
        names = h.ROSTER
        # All five teams include the subject.
        subject = names[0]
        teams = [[subject, *others] for others in list(h.combinations(names[1:], 3))[:5]]
        sets = list(h.builds())[:5]
        layouts = [h.layout_for_amounts(a) for a in
                   list(a for a in h.product(range(6), repeat=6) if sum(a) == 20)[:5]]
        lists = {n: {"teammates": {"key": n+"t", "top": [{"candidate": t} for t in teams]},
                     "runes": {"key": n+"r", "top": [{"candidate": s} for s in sets]},
                     "stats": {"key": n+"s", "top": [{"candidate": {"layout": l}} for l in layouts]}}
                 for n in names}
        try:
            with patch.object(h, "simulate_job", return_value=5):
                with h.Hierarchy(store, validation_battles=10, version={"test": 1}) as runner:
                    char = runner.performance("character", subject, lists)
                    rune = runner.performance("rune", subject, lists)
            self.assertEqual(char["candidate_count"], 125)
            self.assertEqual(rune["candidate_count"], 180)
            self.assertEqual(len(store.rows(char["key"], 125)), 125)
            self.assertEqual(len(store.rows(rune["key"], 180)), 180)
        finally:
            store.close()

    def test_failed_stage_not_published(self):
        store = h.Store(None)
        try:
            with patch.object(h, "simulate_job", side_effect=RuntimeError("failure")):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    with self.assertRaises(RuntimeError):
                        runner.discover("runes", "soul")
            self.assertEqual(store.db.execute("SELECT count(*) FROM stages").fetchone()[0], 0)
            self.assertEqual(store.db.execute("SELECT count(*) FROM candidates").fetchone()[0], 0)
        finally:
            store.close()

    def test_complete_report_reuses_results_and_limits_named_dependencies(self):
        store = h.Store(None)
        try:
            with patch.object(h, "simulate_job", side_effect=lambda job: len(job[1]) // 2):
                with h.Hierarchy(store, validation_battles=12, version={"test": 1}) as runner:
                    first = runner.complete(("logan",))
                    second = runner.complete(("logan",))
            self.assertEqual(first["character_rankings"], second["character_rankings"])
            self.assertEqual(len(first["rune_rankings"]), 36)
            self.assertEqual(second["reuse"]["executed_battles"], 0)
            self.assertEqual(second["reuse"]["requested_battles"], second["reuse"]["reused_battles"])
            self.assertIn("teammates", first["discovery"]["logan"])
            self.assertTrue(all("teammates" not in row for name, row in first["discovery"].items()
                                if name != "logan"))
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
