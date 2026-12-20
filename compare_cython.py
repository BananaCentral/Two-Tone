"""Compare seeded, uncached combat execution in Python and Cython."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from cython_bootstrap import build_directory, ensure_cython


def sample(engine, count):
    if engine == "cython":
        sys.path.insert(0, str(build_directory() / "lib"))
    else:
        os.environ["TWOTONE_DISABLE_NATIVE"] = "1"
    import two_tone as combat
    from rating_runner import run_weighted_battle
    if engine == "cython" and not any(
            combat.__file__.endswith(suffix)
            for suffix in __import__("importlib.machinery", fromlist=["EXTENSION_SUFFIXES"]).EXTENSION_SUFFIXES):
        raise RuntimeError("Cython combat module was not loaded")
    import random
    names = "soul dawn dylan luna logan tsunade lily angel aurora shade".split()
    factories = [getattr(combat, name + "_spec") for name in names]
    rng = random.Random(918)
    jobs = []
    for seed in range(count):
        team = [factory() for factory in rng.sample(factories, 4)]
        enemies = rng.choice([["tiger", "unicorn", "monkey", "slime"],
                              ["bear", "tiger", "goblin", "slime"], ["monkey"] * 5])
        jobs.append((team, enemies, rng.choice(["balanced", "basic_focused", "skill_focused"]), seed))
    digest = hashlib.sha256()
    start = time.perf_counter()
    for team, enemies, profile, seed in jobs:
        result = run_weighted_battle(team, enemies, profile, seed=seed, outcome_only=True)
        digest.update((result["outcome"] + str(result["completed_turns"])).encode())
    return {"seconds": time.perf_counter() - start, "digest": digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--battles", type=int, default=900)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--sample", choices=("python", "cython"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.battles < 1 or args.repeats < 1:
        parser.error("battles and repeats must be positive")
    if args.sample:
        print(json.dumps(sample(args.sample, args.battles)))
        return
    ensure_cython()
    if not (build_directory() / "ready").exists():
        raise SystemExit("A working Cython build is required for comparison.")
    times = {"python": [], "cython": []}
    digests = set()
    env = dict(os.environ)
    env.pop("TWOTONE_DISABLE_NATIVE", None)
    for _ in range(args.repeats):
        for engine in times:
            output = subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), "--sample", engine,
                 "--battles", str(args.battles)], env=env, text=True)
            result = json.loads(output)
            times[engine].append(result["seconds"])
            digests.add(result["digest"])
    medians = {engine: statistics.median(values) for engine, values in times.items()}
    print(json.dumps({"seconds": times, "median_seconds": medians,
                      "speedup": medians["python"] / medians["cython"],
                      "results_match": len(digests) == 1}, indent=2))
    if len(digests) != 1:
        raise SystemExit("Seeded results differ")


if __name__ == "__main__":
    main()
