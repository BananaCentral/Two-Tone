import unittest
from dataclasses import replace
from unittest.mock import patch

from two_tone import Battle, Stats, dawn_spec, soul_spec, enemy_spec
from utility_benchmark import equipped_team, run_utility_benchmark


class UtilityBenchmarkTests(unittest.TestCase):
    def test_dawn_passive_changes_starting_resources_only(self):
        dawn = dawn_spec()
        enemy = enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))
        normal = Battle([dawn, soul_spec()], [enemy])
        disabled = Battle([replace(dawn, disabled_mechanics=("dawn.investment_passive",)),
                           soul_spec()], [enemy])
        self.assertEqual((normal.skill_points, normal.max_skill_points), (5, 7))
        self.assertEqual((disabled.skill_points, disabled.max_skill_points), (3, 5))
        self.assertEqual(disabled.events[0]["amount"]["starting_sp_sources"], {})
        self.assertEqual(normal.events[0]["amount"]["starting_sp_sources"], {"dawn": 2})

    def test_dark_matter_ablation_preserves_stats_and_other_mechanics(self):
        normal = equipped_team(("luna", "dawn"), 0)
        disabled = equipped_team(("luna", "dawn"), 0, "rune.dark_matter.luna")
        self.assertEqual(normal[0].stats, disabled[0].stats)
        self.assertEqual(normal[0].rune_set_strengths, disabled[0].rune_set_strengths)
        enemy = enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))
        for units, expected in ((normal, -1), (disabled, 0)):
            battle = Battle(units, [enemy])
            battle.units["luna"].energy = 100
            battle.act("luna", "meteor_shower")
            self.assertEqual(battle.units["enemy"].action_progress, expected)

    def test_dawn_ultimate_components_can_be_measured_independently(self):
        enemy = enemy_spec("enemy", "Enemy", Stats(1000, 20, 4, 4, 20))
        for suffix, advance, restored, energy in (
            ("", 1, 3, 20), (".advance", 0, 3, 0), (".sp", 1, 0, 20),
            (".energy", 1, 3, 0), ("all", 0, 0, 0)
        ):
            dawn = dawn_spec()
            if suffix:
                mechanic = "dawn.investment_ultimate" + ("" if suffix == "all" else suffix)
                dawn = replace(dawn, disabled_mechanics=(mechanic,))
            battle = Battle([dawn, soul_spec()], [enemy])
            battle.units["dawn"].energy = 80
            battle.skill_points = 1
            battle.act("dawn", "investment_ultimate", "soul")
            self.assertEqual(battle.units["soul"].action_progress, advance)
            self.assertEqual(battle.skill_points, 1 + restored)
            self.assertEqual(battle.units["dawn"].energy, 0)
            self.assertEqual(battle.units["soul"].energy, 40 + energy)

    def test_small_paired_benchmark(self):
        from math import comb
        from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
        from rating_runner import TEST_PROFILES
        # Exercise real paired battles with a small roster for a fast unit test.
        roster = {name: CHARACTER_FACTORIES[name]
                  for name in ("dawn", "soul", "luna", "logan", "shade")}
        with patch("utility_benchmark.CHARACTER_FACTORIES", roster):
            report = run_utility_benchmark(
                range(1), workers=1,
                effects=("dawn.investment_passive", "rune.dark_matter.luna"))
        for effect in report["effects"].values():
            self.assertEqual(effect["paired_battles"], comb(len(roster) - 1, 3)
                             * len(PHASE1_LINEUPS) * len(TEST_PROFILES))
            self.assertIsNone(effect["paired_seed_approx_95_interval_pp"])
            self.assertAlmostEqual(effect["win_rate_delta_pp"],
                                   effect["win_rate_enabled_percent"] -
                                   effect["win_rate_disabled_percent"], places=1)

    def test_standard_sets_cover_every_character(self):
        from rating_report import CHARACTER_FACTORIES
        from utility_benchmark import SETS
        self.assertEqual(set(SETS), set(CHARACTER_FACTORIES))


if __name__ == "__main__":
    unittest.main()
