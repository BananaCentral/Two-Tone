"""Launch a benchmark with compiled modules ahead of the Python sources."""
import os
from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    script, *arguments = sys.argv[1:]
    sys.path.insert(0, str(root / ".native-engine"))
    sys.path.insert(1, str(root))
    sys.argv = [script, *arguments]
    runpy.run_path(script, run_name="__main__")
