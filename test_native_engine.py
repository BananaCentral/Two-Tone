"""Checks for the optional compiled battle runner."""
from pathlib import Path
import subprocess
import sys
import unittest

from native_engine import NATIVE, ROOT, _current, _fingerprint


class NativeEngineTests(unittest.TestCase):
    def test_engine_modes_are_mutually_exclusive(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "phase1_balance_benchmark.py"),
             "--python-only", "--native-engine"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not allowed", result.stderr)

    def test_fingerprint_is_stable(self):
        self.assertEqual(_fingerprint(), _fingerprint())
        self.assertEqual(len(_fingerprint()), 64)

    @unittest.skipUnless(_current(_fingerprint()), "compiled engine has not been built")
    def test_compiled_battles_and_batches_match_python(self):
        command = [sys.executable, str(ROOT / "native_engine_check.py")]
        reference = subprocess.check_output(command, text=True)
        compiled = subprocess.check_output([*command, "--compiled"], text=True)
        self.assertEqual(reference, compiled)


if __name__ == "__main__":
    unittest.main()
