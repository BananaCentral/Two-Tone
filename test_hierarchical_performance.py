"""Contract tests for versioned, win-rate-driven discovery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hierarchical_performance as h


class HierarchyTests(unittest.TestCase):
    def test_presorted_stat_shortlist_matches_general_path(self):
        rows = [
            {"candidate": {"units": dict(zip(h.STATS, amounts))}, "wins": wins, "battles": 20}
            for amounts, wins in [((4, 4, 3, 3, 3, 3), 12),
                                  ((3, 4, 4, 3, 3, 3), 12),
                                  ((3, 3, 4, 4, 3, 3), 12),
                                  ((3, 3, 3, 4, 4, 3), 11)]
        ]
        ordered = sorted(rows, key=h.win_rate_order)
        self.assertEqual(h.shortlist_stat_ties(ordered, 2),
                         h.shortlist_stat_ties(ordered, 2, presorted=True))

    def test_character_score_averages_teams_instead_of_best_build(self):
        rows = [
            {"candidate": {"team": ["a"]}, "wins": 10, "battles": 10},
            {"candidate": {"team": ["a"]}, "wins": 6, "battles": 10},
            {"candidate": {"team": ["b"]}, "wins": 2, "battles": 10},
        ]
        result = h.average_selected_teams(rows)
        self.assertEqual(result["win_rate"], 50)
        self.assertEqual(result["team_count"], 2)
        self.assertEqual(result["teams"][0]["win_rate"], 80)
        self.assertEqual(result["teams"][1]["win_rate"], 20)

    def test_rune_rankings_include_wearers_and_sort_by_rate(self):
        full = ["thorns"] * 4
        mixed = ["unity", "unity", "thorns", "thorns"]
        def row(sets, wins, battles):
            return {"candidate": {"sets": sets}, "wins": wins, "battles": battles}
        rankings = h.rank_rune_builds({
            "dawn": [row(full, 8, 10), row(mixed, 3, 10)],
            "logan": [row(full, 4, 10), row(mixed, 9, 10)],
        })
        self.assertEqual(rankings[0]["best_wearers"], ["dawn"])
        self.assertEqual(rankings[0]["win_rate"], 60)
        self.assertEqual(rankings[1]["best_wearers"], ["logan"])
        self.assertEqual([w["character"] for w in rankings[1]["wearers"]], ["logan", "dawn"])
        summary = h.rune_performance_summary(rankings)
        self.assertEqual(summary["full_sets"][0]["win_rate"], 60)
        self.assertEqual(summary["best_by_character"][0]["character"], "logan")
        self.assertEqual(summary["best_by_character"][0]["win_rate"], 90)
        averages = h.rune_averages_by_character(rankings)
        self.assertEqual([r["win_rate"] for r in averages["dawn"]], [80, 30])
        self.assertEqual([r["win_rate"] for r in averages["logan"]], [90, 40])
        best = h.best_runes_by_character(rankings)
        self.assertEqual(best, [{"character": "logan", "builds": [tuple(mixed)]},
                                {"character": "dawn", "builds": [tuple(full)]}])

    def test_discovery_enemy_counts_by_scale(self):
        self.assertEqual(list(h.REFERENCE_FORMATIONS.values()),
                         [("generic",) * 5, ("generic_1_25",) * 4, ("generic_1_5",) * 3])
        schedule = h.schedule(25, 0, reference=True)
        self.assertEqual({row[1] for row in schedule}, set(h.REFERENCE_FORMATIONS))
        self.assertEqual(schedule[20:], h.schedule(5, 20, reference=True))

    def test_teammate_discovery_uses_its_own_enemy_tiers(self):
        self.assertEqual(list(h.TEAMMATE_FORMATIONS.values()),
                         [("generic",) * 5, ("generic_1_25",) * 4, ("generic_1_5",) * 3])
        matches = h.schedule(20, 0, reference=True, teammates=True)
        self.assertEqual({m[1] for m in matches}, set(h.TEAMMATE_FORMATIONS))
        self.assertEqual({m[1:] for m in matches[:9]},
                         set(h.product(h.TEAMMATE_FORMATIONS, h.PROFILES)))
        with self.assertRaises(ValueError):
            h.schedule(20, 0, teammates=True)

    def test_rune_discovery_uses_requested_enemy_tiers(self):
        self.assertEqual(list(h.RUNE_DISCOVERY_FORMATIONS.values()),
                         [("generic",) * 5, ("generic_1_25",) * 4, ("generic_1_5",) * 3])
        matches = h.schedule(20, 0, reference=True, runes=True)
        self.assertEqual({m[1] for m in matches}, set(h.RUNE_DISCOVERY_FORMATIONS))
        self.assertEqual({m[1:] for m in matches[:9]},
                         set(h.product(h.RUNE_DISCOVERY_FORMATIONS, h.PROFILES)))
        with self.assertRaises(ValueError):
            h.schedule(20, 0, reference=True, teammates=True, runes=True)

    def test_performance_and_discovery_use_requested_encounter_scales(self):
        self.assertEqual(list(h.PERFORMANCE_FORMATIONS.values()),
                         [("generic_2",) * 5, ("generic_2_25",) * 4,
                          ("generic_2_5",) * 3])
        for start in (0, 10000):
            matches = h.schedule(90, start, performance=True)
            self.assertEqual({m[1] for m in matches}, set(h.PERFORMANCE_FORMATIONS))
            self.assertEqual({m[1:] for m in matches[:9]},
                             set(h.product(h.PERFORMANCE_FORMATIONS, h.PROFILES)))
            with patch.object(h, "BatchPlan") as plan:
                h.batch_plan.cache_clear()
                h.batch_plan(matches)
                groups = plan.call_args.args[0]
                self.assertEqual({enemies for enemies, _, _ in groups},
                                 set(h.PERFORMANCE_FORMATIONS.values()))
            h.batch_plan.cache_clear()
        discovery = h.schedule(90, 0, reference=True)
        self.assertEqual({m[1] for m in discovery}, set(h.REFERENCE_FORMATIONS))
        self.assertNotIn("generic_3x", {m[1] for m in discovery})
        self.assertEqual(h.REFERENCE_FORMATIONS["generic_1_5x_small"], ("generic_1_5",) * 3)
        self.assertEqual(h.PERFORMANCE_FORMATIONS["generic_2x_performance"], ("generic_2",) * 5)
        self.assertEqual({m[1:] for m in discovery[:9]},
                         set(h.product(h.REFERENCE_FORMATIONS, h.PROFILES)))
        with self.assertRaises(ValueError):
            h.schedule(20, 0, reference=True, performance=True)

    def test_teammate_discovery_balances_and_reuses_formation_orders(self):
        team = h.ROSTER[:4]
        config = h.configuration(team)
        orders = h.balanced_orders(config)
        self.assertEqual(len(set(orders)), 24)
        for name in team:
            for slot in range(4):
                self.assertEqual(sum(order[slot][0] == name for order in orders[:20]), 5)
        self.assertEqual(orders, h.balanced_orders(h.configuration(tuple(reversed(team)))))
        store = h.Store(None)
        try:
            with patch.object(h, "simulate_job", return_value=5):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    runner.discover("teammates", team[0])
                    executed = store.executed_battles
                    runner.discover("teammates", team[1])
            self.assertLess(store.executed_battles - executed, executed)
            self.assertGreater(store.hits, 0)
        finally:
            store.close()

    def test_reference_schedule_covers_all_policies_and_keeps_subject_first(self):
        schedule = h.schedule(h.DISCOVERY_BATTLES, 0, reference=True)
        self.assertEqual(sorted(sum(row[2] == p for row in schedule) for p in h.PROFILES),
                         [6, 7, 7])
        self.assertEqual({row[1] for row in schedule}, set(h.REFERENCE_FORMATIONS))
        for formation in h.REFERENCE_FORMATIONS:
            self.assertIn(sum(row[1] == formation for row in schedule), (6, 7))
        for profile in h.PROFILES:
            self.assertIn(sum(row[2] == profile for row in schedule), (6, 7))
        self.assertEqual(len({row[1:] for row in schedule[:9]}), 9)
        units = h.reference_configuration(("angel", "shade", "soul", "tsunade"), "shade")
        self.assertEqual(units[0][0], "shade")

    def test_builds_and_constructed_allocations_are_legal(self):
        self.assertEqual(len(list(h.builds())), 55)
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

    def test_complete_stat_allocations_are_battled_without_set_bonuses(self):
        store = h.Store(None)
        seen = []
        def fake(job):
            config, matches = job[:2]
            seen.append(config)
            self.assertEqual(len(matches), h.DISCOVERY_BATTLES)
            # Prefer allocations with more HP, based on their actual layout.
            shade = next(row for row in config if row[0] == "logan")
            return h.layout_totals(shade[2])[0] // 16 % 5
        try:
            candidates = list(h.islice(h.stat_allocations(), 8))
            with (patch.object(h, "stat_allocations", return_value=iter(candidates)),
                  patch.object(h, "simulate_job", side_effect=fake)):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    result = runner.discover("stats", "logan")
            self.assertEqual(result["candidate_count"], 8)
            self.assertEqual(len(result["top"]), h.STAT_TOP)
            self.assertTrue(all("win_rate" in r for r in result["top"]))
            for config in seen:
                for name, sets, layout in config:
                    if name == "logan" and sets:
                        self.assertEqual(sets, ("neutral",) * 4)
                        self.assertEqual(len(layout), 4)
                    else:
                        self.assertFalse(sets)
                        self.assertFalse(layout)
            self.assertEqual(len(store.rows(result["key"], 8)), 8)
        finally:
            store.close()

    def test_discovery_uses_one_equal_length_schedule_even_for_ties(self):
        store = h.Store(None)
        names = h.ROSTER[:8]
        calls = []
        def fake(job):
            config, matches = job
            calls.append(len(matches))
            return 5
        try:
            with patch.object(h, "simulate_job", side_effect=fake):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    result = runner.discovery_stage("test", names[0], {},
                        [(n, ((n, (), ()),)) for n in names])
            self.assertEqual(calls, [h.DISCOVERY_BATTLES] * len(names))
            self.assertTrue(all(r["battles"] == h.DISCOVERY_BATTLES for r in result["top"]))
            self.assertEqual([r["candidate"] for r in result["top"]], sorted(names)[:h.TOP])
        finally:
            store.close()

    def test_teammates_and_runes_are_not_tag_filtered(self):
        store = h.Store(None)
        try:
            with patch.object(h, "simulate_job", return_value=5):
                with h.Hierarchy(store, version={"test": 1}) as runner:
                    self.assertEqual(runner.discover("teammates", "soul")["candidate_count"], __import__("math").comb(len(h.ROSTER) - 1, 3))
                    self.assertEqual(runner.discover("runes", "soul")["candidate_count"], 55)
        finally:
            store.close()

    def test_rune_and_stat_discovery_are_independent_of_teammates(self):
        store = h.Store(None)
        seen = []
        def fake(job):
            config, matches = job
            seen.append(config)
            self.assertEqual(config[0][0], "shade")
            self.assertEqual([row[0] for row in config[1:]], ["generic"] * 3)
            self.assertTrue(all(not row[1] and not row[2] for row in config[1:]))
            return len(matches) // 2
        try:
            allocations = list(h.islice(h.stat_allocations(), 4))
            with (patch.object(h, "simulate_job", side_effect=fake),
                  patch.object(h, "stat_allocations", side_effect=lambda: iter(allocations)),
                  h.Hierarchy(store, version={"test": 1}) as runner):
                discover = runner.discover
                with patch.object(runner, "discover", side_effect=AssertionError("Unexpected dependency")):
                    runes = discover("runes", "shade")
                    stats = discover("stats", "shade")
                    executed = store.executed_battles
                    self.assertEqual(discover("runes", "shade"), runes)
                    self.assertEqual(discover("stats", "shade"), stats)
            self.assertTrue(seen)
            self.assertGreater(executed, 0)
            for result in (runes, stats):
                self.assertEqual(result["reference_team"],
                                 ["shade", "generic", "generic", "generic"])
                self.assertNotIn("teammates", result["dependencies"])
                self.assertTrue(all(r["battles"] == h.DISCOVERY_BATTLES for r in result["top"]))
        finally:
            store.close()

    def test_stat_ties_keep_win_order_and_spread_representatives(self):
        def row(wins, hp, speed):
            units = dict.fromkeys(h.STATS, 0)
            units.update(hp=hp, speed=speed)
            return {"wins": wins, "battles": 25, "win_rate": wins * 4,
                    "candidate": {"units": units}}
        rows = [row(10, 0, 4), row(10, 1, 3), row(10, 4, 0), row(11, 2, 2), row(9, 3, 1)]
        ranked, groups = h.shortlist_stat_ties(rows, 3)
        self.assertEqual([r["wins"] for r in ranked[:3]], [11, 10, 10])
        self.assertEqual(groups[1]["count"], 3)
        self.assertEqual(groups[1]["shortlisted"], 2)
        self.assertEqual(ranked, h.shortlist_stat_ties(list(reversed(rows)), 3)[0])

    def test_reuse_and_version_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.sqlite3"
            with patch.object(h, "simulate_job", side_effect=lambda job: len(job[1]) * 3 // 5) as run:
                calls = []
                for version in (1, 1, 2):
                    store = h.Store(path)
                    try:
                        with h.Hierarchy(store, version={"test": version}) as runner:
                            result = runner.discover("runes", "soul")
                        calls.append(run.call_count)
                        self.assertEqual(store.stage_hits > 0, len(calls) == 2)
                        self.assertEqual(result["top"][0]["win_rate"], 60)
                    finally:
                        store.close()
                self.assertEqual(calls[0], calls[1])
                self.assertEqual(calls[2], 2 * calls[0])

    def test_shortlist_cross_product_and_matched_rune_contexts(self):
        store = h.Store(None)
        names = h.ROSTER
        # All shortlisted teams include the subject.
        subject = names[0]
        teams = [[subject, *others] for others in list(h.combinations(names[1:], 3))[:h.TEAM_TOP]]
        sets = list(h.builds())[:h.RUNE_TOP]
        layouts = [h.layout_for_amounts(a) for a in
                   list(a for a in h.product(range(6), repeat=6) if sum(a) == 20)[:h.STAT_TOP]]
        lists = {n: {"teammates": {"key": n+"t", "top": [{"candidate": t} for t in teams]},
                     "runes": {"key": n+"r", "top": [{"candidate": s} for s in sets]},
                     "stats": {"key": n+"s", "top": [{"candidate": {"layout": l}} for l in layouts]}}
                 for n in names}
        try:
            with patch.object(h, "simulate_job", return_value=5):
                with h.Hierarchy(store, validation_battles=10, version={"test": 1}) as runner:
                    char = runner.performance("character", subject, lists)
                    rune = runner.performance("rune", subject, lists)
            self.assertEqual(char["candidate_count"], 105)
            self.assertEqual(rune["candidate_count"], 1155)
            self.assertEqual(len(store.rows(char["key"], 105)), 105)
            self.assertEqual(len(store.rows(rune["key"], 1155)), 1155)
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
        allocations = list(h.islice(h.stat_allocations(), 8))
        try:
            with (patch.object(h, "stat_allocations", side_effect=lambda: h.islice(allocations, 8)),
                  patch.object(h, "simulate_job", side_effect=lambda job: len(job[1]) // 2)):
                with h.Hierarchy(store, validation_battles=12, version={"test": 1}) as runner:
                    first = runner.complete(("logan",))
                    second = runner.complete(("logan",))
            self.assertEqual(first["character_rankings"], second["character_rankings"])
            self.assertEqual(len(first["rune_rankings"]), 55)
            self.assertEqual(len(first["rune_rankings_by_character"]["logan"]), 55)
            self.assertEqual(len(first["rune"]["logan"]["build_averages"]), 55)
            self.assertNotIn("top", first["rune"]["logan"])
            self.assertEqual(second["reuse"]["executed_battles"], 0)
            self.assertEqual(second["reuse"]["requested_battles"], second["reuse"]["reused_battles"])
            self.assertIn("teammates", first["discovery"]["logan"])
            self.assertTrue(all("teammates" not in row for name, row in first["discovery"].items()
                                if name != "logan"))
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
