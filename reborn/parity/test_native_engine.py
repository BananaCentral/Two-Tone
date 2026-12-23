"""Check the C ABI adapter against the standalone Rust rating probe."""
import subprocess
import unittest

from reborn.parity.native_engine import Prepared, ROOT, battle_values, library
from reborn.parity.policy_probe import TEAMS
from rating_report import PHASE1_LINEUPS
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

    def test_battle_values_releases_each_prepared_battle(self):
        from unittest.mock import Mock, patch
        first, second = Mock(), Mock()
        first.run.return_value = [True]
        second.run.side_effect = RuntimeError("battle failed")
        with patch("reborn.parity.native_engine.prepared", side_effect=[first, second]) as prepare:
            args = (("soul",), {"soul": ("thorns",) * 4}, None, "lineup", "balanced", (0,))
            self.assertEqual(battle_values(*args), [True])
            with self.assertRaisesRegex(RuntimeError, "battle failed"):
                battle_values(*args)
        self.assertEqual(prepare.call_count, 2)
        first.close.assert_called_once()
        second.close.assert_called_once()

    def test_invalid_loadout_rejected(self):
        with self.assertRaises(ValueError):
            Prepared(("soul",), [[Rune("amplify", ("hp", "attack", "speed"))]],
                     ("monkey",), "balanced")

    def test_seed_independent_layout_reuse(self):
        from rune_synergy import recommend_team, synergy_runes, stat_shortlist
        team = TEAMS[0]
        loadouts = recommend_team(team)
        name = team[0]
        layout = stat_shortlist(name, 1, sets=loadouts[name], team=team)[0][1]
        override = (name, layout)
        seeds = tuple(range(12))
        for character in team:
            expected = synergy_runes(character, loadouts[character], 0, team=team)
            for seed in seeds:
                self.assertEqual(expected, synergy_runes(character, loadouts[character], seed, team=team))
        gear = [[Rune(s, triple) for s, triple in zip(loadouts[name], layout)]]
        gear.extend(synergy_runes(n, loadouts[n], 0, team=team) for n in team[1:])
        enemies = PHASE1_LINEUPS["bear_unicorn_goblin_slime"]
        expected = Prepared(team, gear, enemies, "balanced").run(seeds)
        self.assertEqual(expected, battle_values(team, loadouts, override,
                         "bear_unicorn_goblin_slime", "balanced", seeds))


if __name__ == "__main__":
    unittest.main()
