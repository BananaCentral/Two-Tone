import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_bootstrap


class NativeBootstrapTests(unittest.TestCase):
    def test_disabled_does_not_build(self):
        with patch.dict(os.environ, {"TWOTONE_DISABLE_NATIVE": "1"}), \
             patch("native_bootstrap.subprocess.run") as run:
            native_bootstrap.ensure_native()
            run.assert_not_called()

    def test_failed_build_falls_back_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {}, clear=True), \
                 patch.object(native_bootstrap, "__file__", str(root / "native_bootstrap.py")), \
                 patch("two_tone._native_adjust_damage", None), \
                 patch("native_bootstrap._native_is_current", return_value=False), \
                 patch("native_bootstrap.subprocess.run") as run, \
                 contextlib.redirect_stderr(io.StringIO()) as errors:
                run.return_value.returncode = 1
                native_bootstrap.ensure_native()
            self.assertIn("using Python", errors.getvalue())
            self.assertFalse((root / ".native-build-lock").exists())
