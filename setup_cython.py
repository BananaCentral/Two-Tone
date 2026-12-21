"""Build the optional Cython combat engine into an isolated directory."""
import hashlib
import os
import shutil
from pathlib import Path

from Cython.Build import cythonize
from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext

from cython_bootstrap import build_configuration

ROOT = Path(__file__).resolve().parent
MODULES = (
    "two_tone", "rune_combat", "enemy_controller", "rating_runner",
    "battle_executor", "benchmark_batches",
)
def compatibility_compile_args():
    # The Python-compatible extensions generate very large C files. Keep
    # compiler time bounded while leaving the native combat kernel optimized.
    # Explicit compiler flags remain under the caller's control.
    return ["-O1"] if os.name != "nt" and not os.environ.get("CFLAGS") else []


extensions = [Extension(name, [str(ROOT / f"{name}.py")],
                        extra_compile_args=compatibility_compile_args())
              for name in MODULES]
extensions.append(Extension("_twotone_cy_math", [str(ROOT / "twotone_cy_math.pyx")]))
extensions.append(Extension("_twotone_cy_state", [str(ROOT / "twotone_cy_state.pyx")],
                            extra_compile_args=compatibility_compile_args()))
extensions.append(Extension("_twotone_native_core", [str(ROOT / "twotone_native_core.pyx")],
                            language="c++"))


MODULE_KEYS = {}


def compile_modules():
    # Each source gets its own content-addressed generated C directory. This
    # also handles checkouts with older timestamps and compiler setting changes.
    configuration = build_configuration()
    compiled = []
    for extension in extensions:
        digest = hashlib.sha256()
        digest.update(configuration.encode())
        for source in extension.sources:
            digest.update(Path(source).read_bytes())
        key = digest.hexdigest()[:20]
        MODULE_KEYS[extension.name] = key
        generated = ROOT / "build" / "cython-generated" / key
        compiled.extend(cythonize(
            [extension], build_dir=str(generated),
            # Preserve Python argument semantics for quarter-point values.
            compiler_directives={"language_level": 3, "annotation_typing": False},
        ))
    return compiled


class CachedBuildExt(build_ext):
    """Reuse complete extensions when only other combat modules changed."""

    def build_extension(self, extension):
        target = Path(self.get_ext_fullpath(extension.name))
        cached = (ROOT / "build" / "cython-binaries" / MODULE_KEYS[extension.name]
                  / target.name)
        if cached.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cached, target)
            return
        super().build_extension(extension)
        if not self.dry_run and target.is_file():
            cached.parent.mkdir(parents=True, exist_ok=True)
            temporary = cached.with_name(cached.name + f".{os.getpid()}.tmp")
            shutil.copy2(target, temporary)
            os.replace(temporary, cached)


setup(name="two-tone-cython", ext_modules=compile_modules(),
      cmdclass={"build_ext": CachedBuildExt})
