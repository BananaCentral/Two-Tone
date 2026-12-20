"""Optional native arithmetic accelerator. Build with build_ext --inplace."""
from setuptools import Extension, setup

setup(name="two-tone-fast", ext_modules=[
    Extension("_twotone_fast", ["twotone_fast.c"], optional=True),
])
