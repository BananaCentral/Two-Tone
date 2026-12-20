"""Build the optional benchmark accelerator on first use."""
import importlib
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import sysconfig
import time


def _native_is_current(root):
    importlib.invalidate_caches()
    spec = importlib.util.find_spec("_twotone_fast")
    if not spec or not spec.origin:
        return False
    try:
        binary = Path(spec.origin)
        if binary.resolve().parent != root.resolve():
            return False
        return binary.stat().st_mtime_ns >= max(
            (root / name).stat().st_mtime_ns for name in ("twotone_fast.c", "setup_fast.py"))
    except OSError:
        return False


def _restart(env):
    # The engine may already have imported the Python fallback.
    raise SystemExit(subprocess.call([sys.executable, *sys.argv], env=env))


def ensure_native(*, python_only=False):
    """Prefer native code for CLI benchmarks, falling back safely on failure."""
    if python_only:
        from two_tone import _native_adjust_damage
        if _native_adjust_damage is not None:
            _restart(dict(os.environ, TWOTONE_DISABLE_NATIVE="1"))
        return
    if os.environ.get("TWOTONE_DISABLE_NATIVE") or os.environ.get("TWOTONE_NATIVE_BOOTSTRAPPED"):
        return
    root = Path(__file__).resolve().parent
    from two_tone import _native_adjust_damage
    if _native_adjust_damage is not None and _native_is_current(root):
        return

    env = dict(os.environ, TWOTONE_NATIVE_BOOTSTRAPPED="1")
    lock = root / ".native-build-lock"
    acquired = False
    try:
        deadline = time.monotonic() + 30
        while not acquired:
            try:
                lock.mkdir()
                acquired = True
            except FileExistsError:
                if _native_is_current(root):
                    _restart(env)
                if time.monotonic() >= deadline:
                    raise TimeoutError("another native build is still running")
                time.sleep(0.2)
        if not _native_is_current(root) or _native_adjust_damage is None:
            if os.name != "nt" and not env.get("CC"):
                configured = shlex.split(sysconfig.get_config_var("CC") or "")
                if configured and not shutil.which(configured[0]):
                    compiler = shutil.which("cc") or shutil.which("gcc")
                    if compiler:
                        env["CC"] = compiler
            build = subprocess.run(
                [sys.executable, str(root / "setup_fast.py"), "build_ext", "--inplace", "--force"],
                cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=120)
            probe = subprocess.run(
                [sys.executable, "-c", "import _twotone_fast; assert hasattr(_twotone_fast, 'adjust_damage_fast')"],
                cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if build.returncode or probe.returncode or not _native_is_current(root):
                raise RuntimeError("native build or import failed")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Native accelerator unavailable ({exc}); using Python.", file=sys.stderr)
        if _native_adjust_damage is not None:
            _restart(dict(env, TWOTONE_DISABLE_NATIVE="1"))
        return
    finally:
        if acquired:
            lock.rmdir()
    if _native_adjust_damage is None or not _native_is_current(root):
        _restart(env)
    # A stale extension may have been loaded before the rebuild.
    if acquired:
        _restart(env)
