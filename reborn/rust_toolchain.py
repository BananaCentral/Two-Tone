"""Prepare the pinned Rust toolchain and run commands with it from the repo root."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def pinned_version():
    match = re.search(r'^channel\s*=\s*"([^"]+)"', (ROOT / "rust-toolchain.toml").read_text(), re.M)
    if not match:
        raise RuntimeError("Missing toolchain channel in rust-toolchain.toml")
    return match.group(1)


def rustup_target():
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "x86_64": "x86_64",
            "arm64": "aarch64", "aarch64": "aarch64"}.get(machine)
    system = platform.system()
    if not arch or system not in ("Linux", "Darwin", "Windows"):
        raise RuntimeError(f"Unsupported Rust bootstrap platform: {system} {machine}")
    if system == "Windows":
        return f"{arch}-pc-windows-msvc", ".exe"
    if system == "Darwin":
        return f"{arch}-apple-darwin", ""
    libc = "musl" if platform.libc_ver()[0] == "musl" else "gnu"
    return f"{arch}-unknown-linux-{libc}", ""


def download(url, destination):
    with urllib.request.urlopen(url, timeout=120) as source, destination.open("wb") as output:
        shutil.copyfileobj(source, output)


def run_checked(command, env):
    subprocess.run(command, env=env, cwd=ROOT, check=True)


def toolchain_bin(rustup, version, env):
    """Return the actual compiler bin directory when all components are present."""
    try:
        # `rustup which` may install a missing toolchain automatically using
        # the default profile. Check the inventory first to keep installs minimal.
        installed = subprocess.run(
            [str(rustup), "toolchain", "list"], env=env, cwd=ROOT,
            capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        if not any(line.split()[0] == version or line.split()[0].startswith(version + "-")
                   for line in installed if line.split()):
            return None
        result = subprocess.run(
            [str(rustup), "which", "--toolchain", version, "cargo"],
            env=env, cwd=ROOT, capture_output=True, text=True, check=True,
        )
        directory = Path(result.stdout.strip()).parent
        suffix = ".exe" if os.name == "nt" else ""
        if not all((directory / (name + suffix)).is_file()
                   for name in ("cargo", "rustc", "rustfmt", "cargo-clippy", "clippy-driver")):
            return None
        return directory
    except (OSError, subprocess.CalledProcessError):
        return None


def command_env(directory, env, version):
    result = dict(env)
    result["PATH"] = str(directory) + os.pathsep + result.get("PATH", "")
    result["RUSTUP_TOOLCHAIN"] = version
    return result


def ensure_toolchain():
    version = pinned_version()
    original = dict(os.environ)
    system_rustup = shutil.which("rustup")
    if system_rustup:
        directory = toolchain_bin(system_rustup, version, original)
        if directory:
            return command_env(directory, original, version)

    home = Path(os.environ.get("TWOTONE_RUST_HOME", ROOT / ".rust-tools")).resolve()
    cargo_home, rustup_home = home / "cargo", home / "rustup"
    bin_dir = cargo_home / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    env = dict(original, CARGO_HOME=str(cargo_home), RUSTUP_HOME=str(rustup_home))
    env["PATH"] = str(bin_dir) + os.pathsep + original.get("PATH", "")
    suffix = ".exe" if os.name == "nt" else ""
    rustup = bin_dir / ("rustup" + suffix)
    if not rustup.is_file():
        if system_rustup:
            shutil.copy2(system_rustup, rustup)
        else:
            target, suffix = rustup_target()
            url = f"https://static.rust-lang.org/rustup/dist/{target}/rustup-init{suffix}"
            with tempfile.TemporaryDirectory(dir=home) as temp:
                temp = Path(temp)
                installer, checksum = temp / "rustup", temp / "checksum"
                download(url, installer)
                download(url + ".sha256", checksum)
                expected = checksum.read_text().split()[0].lower()
                actual = hashlib.sha256(installer.read_bytes()).hexdigest()
                if not re.fullmatch(r"[0-9a-f]{64}", expected) or actual != expected:
                    raise RuntimeError("Rustup checksum verification failed")
                installer.chmod(0o755)
                shutil.copy2(installer, rustup)
    directory = toolchain_bin(rustup, version, env)
    if directory is None:
        run_checked([str(rustup), "toolchain", "install", version, "--profile", "minimal",
                     "--component", "rustfmt", "--component", "clippy", "--no-self-update"], env)
        directory = toolchain_bin(rustup, version, env)
        if directory is None:
            raise RuntimeError("Rust toolchain installation is incomplete")
    return command_env(directory, env, version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("setup", help="Install or verify the pinned toolchain")
    run = commands.add_parser("run", help="Run a command from the repository root")
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == "run":
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not command:
            parser.error("run requires a command")
    try:
        env = ensure_toolchain()
        if args.action == "setup":
            run_checked(["rustc", "--version"], env)
            run_checked(["cargo", "--version"], env)
            return 0
        return subprocess.call(command, cwd=ROOT, env=env)
    except (OSError, RuntimeError, subprocess.CalledProcessError, urllib.error.URLError) as exc:
        print(f"Rust setup failed: {exc}", file=sys.stderr)
        print("Check network access and the official rustup installation, then retry.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
