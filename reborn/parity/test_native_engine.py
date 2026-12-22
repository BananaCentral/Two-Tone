"""Check the C ABI adapter against the standalone Rust rating probe."""
import subprocess
import unittest

from reborn.parity.native_engine import Prepared, ROOT, library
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
        runes = [Rune(s, ("hp", "attack", "speed"))
                 for s in ("sharpness", "sharpness", "thorns", "thorns")]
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


if __name__ == "__main__":
    unittest.main()
