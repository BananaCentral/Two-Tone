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

The [Hierarchical Performance Testing Standard](Documentation/Hierarchical%20Performance%20Testing%20Standard.md)
defines the current discovery and validation workflow. All battles run in Rust.

```bash
python3 reborn/run_rating.py complete --workers 8 --output Reports/hierarchy.json
python3 reborn/run_rating.py character --name logan
python3 reborn/run_rating.py rune --name logan
python3 reborn/run_rating.py teammates --name logan
python3 reborn/run_rating.py runes --name logan
python3 reborn/run_rating.py stats --name logan
```

Results are persisted in `.cache/hierarchy.sqlite3` by default. Use
`--cache-path PATH` to select a database or `--no-cache` for a fresh run.
Use `results --key STAGE_KEY --offset 0 --limit 20` to page through a
stage's full ranked results. Discovery starts with twenty battles per candidate
across all three policies and adds five for ties affecting the shortlist.
Discovery uses generic enemies at 1×, 1.25× and 1.5× baseline stats and a generic ally reference.
Teammate, Rune set and stat discovery have equal priority and run independently.
Rune and stat discovery use three unequipped generic allies. Stat discovery
tests complete legal allocations and keeps the top five by measured results.
Validation defaults to 90 independent battles per configuration and can be
changed with `--validation-battles`. A complete cold run can be substantial.

## Progression design

See the [Gacha and Character Progression Standard](Documentation/Gacha%20and%20Character%20Progression%20Standard.md) for acquisition, investment, and patch progression rules.

## Mechanics

See the [Bleed standard](Documentation/Bleed.md) for stack consumption and turn timing.

## Checks

```bash
python3 -m unittest discover
python3 -m unittest reborn.test_native_engine reborn.test_rust_toolchain
python3 reborn/rust_toolchain.py run -- python3 reborn/check_change.py
python3 reborn/rust_toolchain.py run -- cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
```

Rust tests cover current combat rules, roster stats, rune effects, timing and rating policies. Older reports and design notes remain available for historical context.

Character and Rune combat rules and balance values live in `reborn/src`. The Python bridge lives in `reborn/native_engine.py`. Python coordinates discovery and reporting.
