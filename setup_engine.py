"""Build the optional compiled battle engine into .native-engine.

Requires Cython 3 and a C compiler. Generated files stay outside the source tree.
"""
from pathlib import Path

from Cython.Build import cythonize
from setuptools import Extension, setup

ROOT = Path(__file__).resolve().parent
MODULES = ("two_tone", "rune_combat", "enemy_controller", "rating_runner", "runes")

extensions = [Extension(name, [str(ROOT / (name + ".py"))]) for name in MODULES]
extensions.append(Extension("_twotone_batch", [str(ROOT / "twotone_batch.pyx")]))
extensions.append(Extension("_twotone_turns", [str(ROOT / "twotone_turns.pyx")]))

setup(
    name="two-tone-native-engine",
    ext_modules=cythonize(
        extensions,
        build_dir=str(ROOT / ".native-engine-build"),
        compiler_directives={
            "language_level": 3,
            "annotation_typing": False,
            "infer_types": False,
            "binding": True,
        },
    ),
)
