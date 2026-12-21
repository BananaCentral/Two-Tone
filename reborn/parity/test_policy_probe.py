"""Smoke tests for the policy experiment and its report."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

PROBE = Path(__file__).with_name("policy_probe.py")


class PolicyProbeTests(unittest.TestCase):
    def test_repeatable_report_and_totals(self):
        command = [sys.executable, str(PROBE), "--seeds", "1", "--start-seed", "17"]
        first = subprocess.check_output(command, text=True)
        self.assertEqual(first, subprocess.check_output(command, text=True))
        report = json.loads(first)
        self.assertEqual(len(report["rows"]), 27)
        self.assertEqual(set(report["summary"]), {"basic_focused", "skill_focused", "balanced"})
        self.assertEqual(len(report["comparisons"]), 3)
        for profile, summary in report["summary"].items():
            rows = [row for row in report["rows"] if row["profile"] == profile]
            self.assertEqual(summary["battles"], sum(row["seeds"] for row in rows))
            self.assertEqual(summary["wins"], sum(row["wins"] for row in rows))
        for comparison in report["comparisons"]:
            self.assertIsNone(comparison["approx_95pct_interval_pp"])

    def test_invalid_seed_count_fails(self):
        result = subprocess.run([sys.executable, str(PROBE), "--seeds", "0"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
