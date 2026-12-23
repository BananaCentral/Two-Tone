"""Contract tests for versioned, win-rate-driven discovery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hierarchical_performance as h


class HierarchyTests(unittest.TestCase):
    def test_candidates_are_exhaustive_and_legal(self):
        self.assertEqual(len(list(h.builds())), 36)
        layouts = h.stat_layouts()
        self.assertEqual(sum(count for _, _, count in layouts), 150000)
        self.assertEqual(len({total for total, _, _ in layouts}), len(layouts))
        for total, layout, _ in layouts:
            self.assertEqual(len({p[0] for p in layout}), 4)
            self.assertTrue(all(len(set(p)) == 4 for p in layout))
            self.assertEqual(h.layout_totals(layout), total)

    def test_reference_is_unequipped_and_stat_discovery_is_neutral(self):
        store = h.Store(None)
        seen = []
        def fake(job):
            config, matches = job
            seen.append(config)
            self.assertEqual(len(matches), 10)
            return 4
        try:
            with patch.object(h, "simulate_job", side_effect=fake), \
                 patch.object(h, "stat_layouts", return_value=h.stat_layouts()[:3]):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    result = runner.discover("stats", "logan")
            self.assertEqual(result["candidate_count"], 3)
            for config in seen:
                for name, sets, layout in config:
                    self.assertEqual(sets, ("neutral",) * 4 if name == "logan" else ())
                    self.assertEqual(len(layout), 4 if name == "logan" else 0)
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
            with patch.object(h, "simulate_job", return_value=6) as run:
                for version, expected_hits in ((1, 0), (1, 1), (2, 0)):
                    store = h.Store(path)
                    try:
                        with h.Hierarchy(store, version={"test": version}) as runner:
                            result = runner.discover("runes", "soul")
                        self.assertEqual(store.stage_hits, expected_hits)
                        self.assertEqual(result["top"][0]["win_rate"], 60)
                    finally:
                        store.close()
                self.assertEqual(run.call_count, 72)

    def test_top_five_cross_product_and_matched_rune_contexts(self):
        store = h.Store(None)
        names = h.ROSTER
        # All five teams include the subject.
        subject = names[0]
        teams = [[subject, *others] for others in list(h.combinations(names[1:], 3))[:5]]
        sets = list(h.builds())[:5]
        layouts = [layout for _, layout, _ in h.stat_layouts()[:5]]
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
        small_layouts = h.stat_layouts()[:2]
        try:
            with (patch.object(h, "stat_layouts", return_value=small_layouts),
                  patch.object(h, "simulate_job", side_effect=lambda job: len(job[1]) // 2)):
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
