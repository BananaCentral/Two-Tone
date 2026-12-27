"""Compare two release libraries on identical seeded rating battles."""
import argparse
import ctypes as c
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
from time import process_time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import reborn.native_engine as engine
from benchmark_config import PROBE_TEAMS as TEAMS
from benchmark_config import PHASE1_LINEUPS
from runes import Rune


def load_library(path):
    lib = c.CDLL(str(path.resolve()))
    ptr = c.POINTER(c.c_uint8)
    lib.reborn_abi_version.restype = c.c_uint32
    if lib.reborn_abi_version() != 8:
        raise RuntimeError("Unsupported ABI")
    lib.reborn_prepare.argtypes = [ptr, c.c_size_t, ptr, c.c_size_t, ptr, c.c_uint8]
    lib.reborn_prepare.restype = c.c_void_p
    lib.reborn_run.argtypes = [c.c_void_p, c.POINTER(c.c_uint64), c.c_size_t, ptr]
    lib.reborn_run.restype = c.c_int32
    lib.reborn_free.argtypes = [c.c_void_p]
    lib.reborn_free.restype = None
    return lib


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--seeds", type=int, default=5000)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.seeds < 1 or args.rounds < 1:
        parser.error("Seeds and rounds must be positive")
    libs = [load_library(args.baseline), load_library(args.candidate)]
    from hierarchical_performance import reference_layout
    gear = [Rune(s, stats) for s, stats in
            zip(("sharpness", "sharpness", "thorns", "thorns"), reference_layout())]
    preparations = []
    for lib in libs:
        engine.library = lambda lib=lib: lib
        preparations.append([engine.Prepared(team, [gear]*4, foes, profile)
                             for team in TEAMS for foes in PHASE1_LINEUPS.values()
                             for profile in engine.PROFILES])
    times = [[], []]
    expected = None
    for turn in range(args.rounds):
        for index in ((0, 1) if turn % 2 == 0 else (1, 0)):
            digest = hashlib.sha256()
            start = process_time()
            for prepared in preparations[index]:
                digest.update(bytes(prepared.run(range(args.seeds))))
            times[index].append(round(process_time() - start, 4))
            if expected is None:
                expected = digest.digest()
            elif digest.digest() != expected:
                raise RuntimeError("Battle outcomes differ")
    print(json.dumps({"battles_per_round": len(preparations[0]) * args.seeds,
                      "cpu_seconds": times, "median_seconds": list(map(median, times)),
                      "outcomes_sha256": expected.hex()}, indent=2))


if __name__ == "__main__":
    main()
