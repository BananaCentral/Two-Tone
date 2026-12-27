"""Check the C ABI adapter against the standalone Rust rating probe."""
import subprocess
import unittest

from reborn.native_engine import BatchPlan, Prepared, PreparedAllies, ROOT, library
from benchmark_config import PROBE_TEAMS as TEAMS
from benchmark_config import PHASE1_LINEUPS
from runes import Rune


class NativeEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            library()
        except OSError as exc:
            raise unittest.SkipTest("Build the release Rust library first") from exc
        cls.probe = ROOT / "reborn/target/release/examples/rating_probe"
        if not cls.probe.exists():
            raise unittest.SkipTest("Build the release rating probe first")

    def test_all_formations_profiles_and_teams(self):
        output = subprocess.check_output([str(self.probe), "3", "mixed", "all"], text=True)
        expected = {}
        for line in output.splitlines():
            team, formation, profile, seed, outcome, _ = line.split()
            expected[int(team), int(formation), profile, int(seed)] = outcome == "win"
        runes = []
        for index, rune_set in enumerate(("sharpness", "sharpness", "thorns", "thorns")):
            stats = ["hp", "attack", "speed", "physical_defense"]
            stats[0], stats[index] = stats[index], stats[0]
            runes.append(Rune(rune_set, tuple(stats)))
        for ti, team in enumerate(TEAMS):
            for fi, enemies in enumerate(PHASE1_LINEUPS.values()):
                for profile in ("basic_focused", "skill_focused", "balanced"):
                    prepared = Prepared(team, [runes] * 4, enemies, profile)
                    actual = prepared.run(range(3))
                    self.assertEqual(actual, prepared.run(range(3)))
                    self.assertEqual(actual, [expected[ti, fi, profile, s] for s in range(3)])

    def test_invalid_loadout_rejected(self):
        with self.assertRaises(ValueError):
            Prepared(("soul",), [[Rune("amplify", ("hp", "attack", "speed"))]],
                     ("monkey",), "balanced")

    def test_reused_allies_match_fresh_preparations(self):
        layout = (("hp", "attack", "speed", "physical_defense"),
                  ("attack", "hp", "speed", "physical_defense"),
                  ("speed", "hp", "attack", "physical_defense"),
                  ("physical_defense", "hp", "attack", "speed"))
        gear = tuple(Rune(s, p) for s, p in zip(("unity", "unity", "thorns", "thorns"), layout))
        team = ("logan", "generic", "generic", "generic")
        loadout = (gear, (), (), ())
        allies = PreparedAllies(team, loadout)
        for enemies in (("generic",) * 5, ("generic_1_25",) * 4, ("generic_1_5",) * 3):
            for profile in ("basic_focused", "skill_focused", "balanced"):
                fresh = Prepared(team, loadout, enemies, profile)
                reused = Prepared.from_allies(allies, enemies, profile)
                try:
                    self.assertEqual(fresh.run(range(20)), reused.run(range(20)))
                finally:
                    fresh.close()
                    reused.close()

    def test_group_evaluation_matches_individual_battles(self):
        team = ("logan", "generic", "generic", "generic")
        loadout = ((), (), (), ())
        allies = PreparedAllies(team, loadout)
        groups = [(enemies, profile, tuple(range(5)))
                  for enemies in (("generic",) * 5, ("generic_1_25",) * 4, ("generic_1_5",) * 3)
                  for profile in ("basic_focused", "skill_focused", "balanced")]
        expected = 0
        for enemies, profile, seeds in groups:
            battle = Prepared.from_allies(allies, enemies, profile)
            try:
                expected += sum(battle.run(seeds))
            finally:
                battle.close()
        self.assertEqual(allies.evaluate(BatchPlan(groups)), expected)
        with self.assertRaises(ValueError):
            BatchPlan([(groups[0][0], groups[0][1], (-1,))])

    def test_configuration_encoding_matches_rune_objects(self):
        layout = (("hp", "attack", "speed", "physical_defense"),
                  ("attack", "hp", "speed", "physical_defense"),
                  ("speed", "hp", "attack", "physical_defense"),
                  ("physical_defense", "hp", "attack", "speed"))
        sets = ("unity", "unity", "thorns", "thorns")
        team = ("logan", "generic", "generic", "generic")
        old = PreparedAllies(team, (tuple(Rune(s, l) for s, l in zip(sets, layout)), (), (), ()))
        new = PreparedAllies.from_configuration((("logan", sets, layout),
                                                  ("generic", (), ()), ("generic", (), ()),
                                                  ("generic", (), ())))
        self.assertEqual(bytes(old.characters), bytes(new.characters))
        self.assertEqual(bytes(old.equipment), bytes(new.equipment))

    def test_generic_reference_benchmark(self):
        results = []
        for profile in ("basic_focused", "skill_focused", "balanced"):
            battle = Prepared(("shade", "generic", "generic", "generic"), [()] * 4,
                              ("generic",) * 4, profile)
            try:
                wins = battle.run(range(20))
                self.assertEqual(wins, battle.run(range(20)))
                results.append(wins)
            finally:
                battle.close()
        self.assertGreater(len({tuple(row) for row in results}), 1)

    def test_generic_enemy_tiers(self):
        for enemies in (("generic",) * 4,
                        ("generic_1_25",) * 4,
                        ("generic_1_5",) * 4,
                        ("generic_1_75",) * 4,
                        ("generic_2",) * 4,
                        ("generic_3",) * 4,
                        ("generic_2_5",) * 4,
                        ("generic_2_25",) * 4):
            for profile in ("basic_focused", "skill_focused", "balanced"):
                battle = Prepared(("shade", "generic", "generic", "generic"),
                                  [()] * 4, enemies, profile)
                try:
                    self.assertEqual(battle.run(range(10)), battle.run(range(10)))
                finally:
                    battle.close()

    def test_neutral_equipment_and_set_equipment_are_deterministic(self):
        layout = (("hp", "attack", "speed", "physical_defense"),
                  ("attack", "hp", "speed", "physical_defense"),
                  ("speed", "hp", "attack", "physical_defense"),
                  ("physical_defense", "hp", "attack", "speed"))
        for set_id in ("neutral", "sharpness", "thorns"):
            battle = Prepared(("soul",), [[Rune(set_id, p) for p in layout]],
                              ("monkey",), "balanced")
            try:
                self.assertEqual(battle.run(range(10)), battle.run(range(10)))
            finally:
                battle.close()


if __name__ == "__main__":
    unittest.main()
