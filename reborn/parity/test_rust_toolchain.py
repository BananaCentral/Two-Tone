"""Tests for toolchain discovery without requiring a Rust installation."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from reborn import rust_toolchain


class RustToolchainTests(unittest.TestCase):
    def test_missing_toolchain_does_not_trigger_implicit_install(self):
        result = subprocess.CompletedProcess([], 0, stdout="stable-x86_64-unknown-linux-gnu\n")
        with patch.object(rust_toolchain.subprocess, "run", return_value=result) as run:
            self.assertIsNone(rust_toolchain.toolchain_bin("rustup", "1.100.1", {}))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], ["rustup", "toolchain", "list"])

    def test_installed_toolchain_requires_all_components(self):
        with tempfile.TemporaryDirectory() as directory:
            bin_dir = Path(directory)
            suffix = ".exe" if os.name == "nt" else ""
            for name in ("cargo", "rustc", "rustfmt", "cargo-clippy", "clippy-driver"):
                (bin_dir / (name + suffix)).touch()
            results = [
                subprocess.CompletedProcess([], 0, stdout="1.100.1-host\n"),
                subprocess.CompletedProcess([], 0, stdout=str(bin_dir / ("cargo" + suffix)) + "\n"),
            ]
            with patch.object(rust_toolchain.subprocess, "run", side_effect=results):
                self.assertEqual(rust_toolchain.toolchain_bin("rustup", "1.100.1", {}), bin_dir)
            (bin_dir / ("rustfmt" + suffix)).unlink()
            with patch.object(rust_toolchain.subprocess, "run", side_effect=results):
                self.assertIsNone(rust_toolchain.toolchain_bin("rustup", "1.100.1", {}))

    def test_container_uses_pinned_version(self):
        dockerfile = (rust_toolchain.ROOT / ".devcontainer/Dockerfile").read_text()
        version = rust_toolchain.pinned_version()
        self.assertIn(f"FROM rust:{version}-bookworm", dockerfile)

    def test_command_environment_preserves_existing_settings(self):
        env = rust_toolchain.command_env(Path("toolchain"), {"PATH": "original", "OTHER": "value"}, "1.100.1")
        self.assertEqual(env["PATH"], "toolchain" + os.pathsep + "original")
        self.assertEqual(env["OTHER"], "value")
        self.assertEqual(env["RUSTUP_TOOLCHAIN"], "1.100.1")


if __name__ == "__main__":
    unittest.main()
