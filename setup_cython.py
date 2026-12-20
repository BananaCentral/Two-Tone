"""Build the optional Cython combat engine into an isolated directory."""
from pathlib import Path

from Cython.Build import cythonize
from setuptools import Extension, setup

ROOT = Path(__file__).resolve().parent
MODULES = (
    "two_tone", "rune_combat", "enemy_controller", "rating_runner",
    "battle_executor", "benchmark_batches",
)
extensions = [Extension(name, [str(ROOT / f"{name}.py")]) for name in MODULES]
extensions.append(Extension("_twotone_cy_math", [str(ROOT / "twotone_cy_math.pyx")]))

setup(
    name="two-tone-cython",
    # Existing Python annotations sometimes say int for quarter-point values.
    # Preserve Python argument semantics; C types are explicit in the .pyx.
    ext_modules=cythonize(
        extensions,
        build_dir=str(ROOT / "build" / "cython-generated"),
        force=True,
        compiler_directives={"language_level": 3, "annotation_typing": False},
    ),
)
