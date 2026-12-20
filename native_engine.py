"""Build and launch the optional compiled benchmark engine."""
import hashlib
import importlib.machinery
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
NATIVE = ROOT / ".native-engine"
LOCK = ROOT / ".native-engine-build-lock"
MODULES = ("two_tone", "rune_combat", "enemy_controller", "rating_runner", "runes", "_twotone_batch", "_twotone_turns")
SOURCES = (*[name + ".py" for name in MODULES[:5]], "twotone_batch.pyx", "twotone_turns.pyx",
           "setup_engine.py", "native_engine.py", "native_engine_check.py")


def _fingerprint():
    digest = hashlib.sha256(sys.version.encode())
    digest.update(sys.implementation.cache_tag.encode())
    for name in SOURCES:
        digest.update(name.encode())
        digest.update((ROOT / name).read_bytes())
    return digest.hexdigest()


def _current(fingerprint):
    try:
        return ((NATIVE / "fingerprint").read_text() == fingerprint
                and all(any((NATIVE / (name + suffix)).is_file()
                            for suffix in importlib.machinery.EXTENSION_SUFFIXES)
                        for name in MODULES))
    except OSError:
        return False


def ensure_compiled_engine():
    """Build on demand, verify against Python, then restart with extensions first."""
    fingerprint = _fingerprint()
    if os.environ.get("TWOTONE_COMPILED_ENGINE") == fingerprint:
        return
    if not _current(fingerprint):
        deadline = time.monotonic() + 600
        owned = False
        while True:
            try:
                LOCK.mkdir()
                owned = True
                break
            except FileExistsError:
                if _current(fingerprint):
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("Timed out waiting for the native engine build lock")
                time.sleep(0.2)
        if owned:
            try:
                if not _current(fingerprint):
                    _build_locked(fingerprint)
            finally:
                LOCK.rmdir()
    env = dict(os.environ, TWOTONE_COMPILED_ENGINE=fingerprint)
    raise SystemExit(subprocess.call(
        [sys.executable, str(ROOT / "native_engine_entry.py"), *sys.argv], env=env))


def _build_locked(fingerprint):
    env = dict(os.environ)
    if os.name != "nt":
        env["CFLAGS"] = (env.get("CFLAGS", "") + " -O2 -g0").strip()
    command = [sys.executable, str(ROOT / "setup_engine.py"), "build_ext",
               "--build-lib", str(NATIVE), "--build-temp",
               str(ROOT / ".native-engine-build" / "temp")]
    build = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    if build.returncode:
        raise RuntimeError("Native engine build failed. Install Cython 3 and a C compiler. "
                           + build.stderr[-1500:])
    check = [sys.executable, str(ROOT / "native_engine_check.py")]
    reference = subprocess.run(check, cwd=ROOT, capture_output=True, text=True)
    compiled = subprocess.run([*check, "--compiled"], cwd=ROOT, capture_output=True, text=True)
    if reference.returncode or compiled.returncode or reference.stdout != compiled.stdout:
        raise RuntimeError("Native engine parity check failed. "
                           + (compiled.stderr or reference.stderr)[-1500:])
    (NATIVE / "fingerprint").write_text(fingerprint)
