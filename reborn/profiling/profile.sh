#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$root"
RUSTFLAGS="-C debuginfo=2 -C force-frame-pointers=yes -C relocation-model=static -C link-arg=-no-pie" \
  CARGO_TARGET_DIR="$work/target" cargo build --release --manifest-path reborn/Cargo.toml --offline
gcc -shared -fPIC -O2 -o "$work/sample.so" reborn/profiling/sample.c
binary="$work/target/release/reborn-bench"
battles=${1:-600000}
if (( $# )); then shift; fi
if (( $# == 0 )); then set -- --roster; fi
run_profile() {
  echo "=== $* ==="
  TWOTONE_SAMPLE_PATH="$work/samples.txt" LD_PRELOAD="$work/sample.so" \
    "$binary" "$@" --battles "$battles" --workers 1
  python3 reborn/profiling/summarize.py "$binary" "$work/samples.txt"
}
for fixture in "$@"; do
  case "$fixture" in
    --roster|--characters|--timing) run_profile "$fixture" ;;
    --kits)
      for kit in soul dawn dylan luna logan lily tsunade angel aurora shade; do
        run_profile --kit "$kit"
      done
      ;;
    --enemies)
      for tier in grunt elite boss; do
        run_profile --roster --enemies "$tier"
      done
      ;;
    --runes)
      for set in amplify recycle aftermath unity dark_matter eternal_sun thorns sharpness armored_assault; do
        run_profile --characters --enemies boss --rune "$set"
      done
      ;;
    *) echo "Unknown profile fixture: $fixture" >&2; exit 2 ;;
  esac
done
