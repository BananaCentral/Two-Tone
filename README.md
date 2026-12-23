# Two-Tone

Two-Tone is a turn-based combat simulator. Reborn is the Rust combat engine. Python coordinates team selection, rune allocation, benchmark scheduling and reports.

## Setup

From the repository root, run

```bash
python3 reborn/rust_toolchain.py setup
python3 reborn/rust_toolchain.py run -- cargo build --release --offline --manifest-path reborn/Cargo.toml --lib
```

The release library is required for Python-driven battles. Rebuild it after changing Rust code. The pinned toolchain and vendored Cargo dependencies are configured in the repository.

## Performance tests

Run the unified character and rune benchmark

```bash
python3 reborn/run_rating.py --workers 8 --seeds 100
```

The run is uncached by default. To reuse battle counts, supply `--cache-path PATH`. Use `--output PATH` to choose the report destination. The report includes character ratings, rune ratings and tested builds.

The report-view entry point also supports character-only and rune-only views

```bash
python3 phase1_balance_benchmark.py --no-cache --view character
python3 phase1_balance_benchmark.py --no-cache --view runes
```

## Checks

```bash
python3 -m unittest discover
python3 -m unittest reborn.test_native_engine reborn.test_rust_toolchain
python3 reborn/rust_toolchain.py run -- python3 reborn/check_change.py
python3 reborn/rust_toolchain.py run -- cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
```

Rust tests cover current combat rules, roster stats, rune effects, timing and rating policies. Older reports and design notes remain available for historical context.

Character and rune metadata live in `balance_parameters.py` and `content_tags.py`. The Rust combat implementation lives in `reborn/src`. The Python bridge lives in `reborn/native_engine.py`.
