"""Build and launch the optional Cython combat engine before importing it."""
import hashlib
import importlib.util
import importlib.metadata
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import sysconfig
import time

ROOT = Path(__file__).resolve().parent
SOURCES = ("two_tone.py", "rune_combat.py", "enemy_controller.py",
           "rating_runner.py", "battle_executor.py", "benchmark_batches.py",
           "twotone_cy_math.pyx", "twotone_cy_state.pyx", "twotone_native_core.pyx",
           "setup_cython.py")


def build_configuration():
    """Identify compiler settings shared by reusable generated files and objects."""
    try:
        version = importlib.metadata.version("Cython")
    except importlib.metadata.PackageNotFoundError:
        version = "unavailable"
    digest = hashlib.sha256()
    digest.update(str((sys.implementation.cache_tag, sysconfig.get_platform(), version,
                       os.environ.get("CC"), os.environ.get("CFLAGS"),
                       os.environ.get("LDFLAGS"))).encode())
    digest.update((ROOT / "setup_cython.py").read_bytes())
    return digest.hexdigest()[:20]


def build_directory():
    digest = hashlib.sha256()
    digest.update(build_configuration().encode())
    for name in SOURCES:
        digest.update(name.encode())
        digest.update((ROOT / name).read_bytes())
    return ROOT / "build" / "cython" / digest.hexdigest()[:20]


def _launch(lib):
    env = dict(os.environ, TWOTONE_CYTHON_ACTIVE="1")
    # -c lets the compiled modules take precedence over the source directory.
    code = ("import sys,runpy; lib,root,script=sys.argv[1:4]; "
            "sys.path[:0]=[lib,root]; sys.argv=[script,*sys.argv[4:]]; "
            "runpy.run_path(script,run_name='__main__')")
    raise SystemExit(subprocess.call(
        [sys.executable, "-c", code, str(lib), str(ROOT), *sys.argv], env=env))


def ensure_cython(*, python_only=False):
    if python_only:
        # The CLI imports the reference engine before reaching this function.
        # Restart if a legacy native extension was already loaded.
        import two_tone
        if two_tone._native_adjust_damage is not None and not os.environ.get("TWOTONE_DISABLE_NATIVE"):
            env = dict(os.environ, TWOTONE_DISABLE_NATIVE="1")
            raise SystemExit(subprocess.call([sys.executable, *sys.argv], env=env))
        return
    if os.environ.get("TWOTONE_DISABLE_NATIVE"):
        return
    if os.environ.get("TWOTONE_CYTHON_ACTIVE"):
        return
    directory = build_directory()
    lib = directory / "lib"
    marker = directory / "ready"
    if marker.exists():
        _launch(lib)
    if importlib.util.find_spec("Cython") is None:
        print("Cython unavailable; using Python. Install with: python -m pip install Cython setuptools",
              file=sys.stderr)
        return
    lock = ROOT / "build" / ".cython-lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    acquired = False
    try:
        deadline = time.monotonic() + 600
        while not acquired:
            try:
                lock.mkdir()
                acquired = True
            except FileExistsError:
                if marker.exists():
                    _launch(lib)
                if time.monotonic() >= deadline:
                    raise TimeoutError("another Cython build is still running")
                time.sleep(0.2)
        if not marker.exists():
            env = dict(os.environ)
            if os.name != "nt" and not env.get("CC"):
                compiler = shlex.split(sysconfig.get_config_var("CC") or "")
                if compiler and not shutil.which(compiler[0]):
                    fallback = shutil.which("cc") or shutil.which("gcc")
                    if fallback:
                        env["CC"] = fallback
            if os.name != "nt" and not env.get("CXX"):
                compiler = shlex.split(sysconfig.get_config_var("CXX") or "")
                if compiler and not shutil.which(compiler[0]):
                    fallback = shutil.which("c++") or shutil.which("g++")
                    if fallback:
                        env["CXX"] = fallback
            result = subprocess.run(
                [sys.executable, "setup_cython.py", "build_ext",
                 "--build-lib", str(lib), "--build-temp",
                 str(ROOT / "build" / "cython-objects" / build_configuration())],
                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=600)
            if result.returncode:
                raise RuntimeError(result.stdout[-2000:])
            probe = subprocess.run(
                [sys.executable, "-c",
                 "import sys; sys.path[:0]=sys.argv[1:3]; "
                 "import two_tone, rune_combat, enemy_controller, rating_runner, "
                 "battle_executor, benchmark_batches, _twotone_cy_math, _twotone_cy_state, _twotone_native_core; "
                 "assert two_tone.__file__.startswith(sys.argv[1])",
                 str(lib), str(ROOT)], cwd=ROOT, capture_output=True, text=True, timeout=60)
            if probe.returncode:
                raise RuntimeError(probe.stderr[-2000:])
            marker.write_text("ready\n", encoding="ascii")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Cython build unavailable ({exc}); using Python.", file=sys.stderr)
        return
    finally:
        if acquired:
            lock.rmdir()
    _launch(lib)
