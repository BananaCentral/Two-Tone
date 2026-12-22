"""Run standard Reborn change checks and optional cold performance measurements."""
import argparse
from pathlib import Path
import subprocess
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "reborn/Cargo.toml"


def run(*command):
    print("+", *command, flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Run the full uncached rating benchmark")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--output-dir", type=Path, help="New or empty directory for benchmark reports")
    parser.add_argument("--baseline-library", type=Path,
                        help="Compare a compatible baseline release library on fixed battles")
    parser.add_argument("--comparison-seeds", type=int, default=5000)
    parser.add_argument("--comparison-rounds", type=int, default=5)
    args = parser.parse_args()
    if args.comparison_seeds < 1 or args.comparison_rounds < 1:
        parser.error("Comparison seeds and rounds must be positive")
    if args.workers < 1 or args.seeds < 2:
        parser.error("Use at least one worker and two seeds")
    if args.full and not args.output_dir:
        parser.error("--full requires --output-dir")
    if args.full and not sys.platform.startswith("linux"):
        parser.error("--full requires Linux for process-tree memory sampling")
    output = args.output_dir.resolve() if args.output_dir else None
    if args.full and output.exists() and any(output.iterdir()):
        parser.error("--output-dir must be empty to preserve existing reports")
    baseline = args.baseline_library.resolve() if args.baseline_library else None
    if baseline and not baseline.is_file():
        parser.error("--baseline-library must be an existing file")

    missing = [name for name in ("cargo", "rustc") if shutil.which(name) is None]
    if missing:
        parser.error(
            f"Missing {', '.join(missing)}. Install Rust with rustup, then add "
            "the Cargo bin directory to PATH and run rustup default stable."
        )
    for executable in ("cargo", "rustc"):
        probe = subprocess.run([executable, "--version"], capture_output=True, text=True)
        if probe.returncode:
            parser.error(f"{executable} is unavailable: {probe.stderr.strip()}")

    run("cargo", "test", "--release", "--offline", "--manifest-path", MANIFEST)
    run(sys.executable, "reborn/parity/generate_cases.py", "--check")
    run(sys.executable, "reborn/parity/rating_cases.py", "--check")

    if args.full or baseline:
        run("cargo", "build", "--release", "--offline", "--manifest-path", MANIFEST, "--lib")
    if baseline:
        library = ROOT / "reborn/target/release/libtwotone_reborn.so"
        if not library.exists():
            parser.error("Baseline comparison currently expects a Linux .so release library")
        run(sys.executable, "reborn/profiling/compare_native.py", str(baseline), str(library),
            "--seeds", str(args.comparison_seeds), "--rounds", str(args.comparison_rounds))
    if args.full:
        output.mkdir(parents=True, exist_ok=True)
        run(sys.executable, "reborn/profiling/measure_run.py",
            "--output", str(output / "resources.json"), "--", sys.executable,
            "reborn/run_rating.py", "--workers", str(args.workers), "--seeds", str(args.seeds),
            "--build-limit", "7", "--max-formations", "7",
            "--output", str(output / "ratings.json.gz"))


if __name__ == "__main__":
    main()
