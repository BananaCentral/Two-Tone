"""Sample native Rust instruction pointers during a serial cold rating run.

Requires Linux x86-64, a C compiler, nm, and the release Rust library.
"""
import argparse
from bisect import bisect_right
from collections import Counter
import ctypes
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def summarize(library, samples):
    symbols = []
    for line in subprocess.check_output(["nm", "-n", "-C", str(library)], text=True).splitlines():
        fields = line.split(" ", 2)
        if len(fields) == 3 and fields[1].lower() == "t":
            symbols.append((int(fields[0], 16), fields[2]))
    addresses = [address for address, _ in symbols]
    counts = Counter()
    total = 0
    for line in samples.read_text().splitlines():
        path, offset = line.rsplit(" ", 1)
        total += 1
        if library.name not in path:
            continue
        index = bisect_right(addresses, int(offset, 16)) - 1
        if index >= 0:
            counts[symbols[index][1]] += 1
    native = sum(counts.values())
    return {"samples": total, "rust_samples": native,
            "timing_samples": sum(n for name, n in counts.items() if "twotone_reborn::timing::" in name),
            "functions": [{"name": name, "samples": n, "rust_percent": round(100*n/native, 2)}
                          for name, n in counts.most_common(30)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64" or args.seeds < 2:
        parser.error("Requires Linux x86-64 and at least two seeds")
    from hierarchical_performance import configuration, reference_team, schedule, simulate_job
    library = ROOT / "reborn/target/release/libtwotone_reborn.so"
    with tempfile.TemporaryDirectory() as tmp:
        sampler = Path(tmp) / "sampler.so"
        samples = Path(tmp) / "samples.txt"
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(sampler),
                        str(Path(__file__).with_name("sample_native.c")), "-ldl"], check=True)
        sampler_lib = ctypes.CDLL(str(sampler))
        sampler_lib.start_sampling.restype = ctypes.c_int
        sampler_lib.stop_sampling.argtypes = [ctypes.c_char_p]
        if sampler_lib.start_sampling():
            raise RuntimeError("Could not start CPU sampler")
        start = perf_counter()
        try:
            wins = simulate_job((configuration(reference_team("soul")), schedule(args.seeds, 10000)))
        finally:
            elapsed = perf_counter() - start
            sampler_lib.stop_sampling(str(samples).encode())
        result = summarize(library, samples)
    result.update(seeds=args.seeds, workers=1, sampled_wall_seconds=round(elapsed, 3),
                  wins=wins,
                  method="Linux ITIMER_PROF instruction-pointer samples at 2 ms; nearest text symbol")
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
