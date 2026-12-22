# Reborn validation audit

## Resolved

Luna's own attacks now trigger Ricochet against existing marks in the Python,
Cython and Rust implementations. A mark applied by the current attack does not
trigger from that same attack. The character sheet and regression tests reflect
this rule.

The scripted parity fixtures now include additional character, rune and enemy
status state. This exposed and fixed Rust cleanup of Logan's taunts and Aurora's
field when their source is knocked out. The fixtures exercise selected scenarios
and do not cover every possible status interaction.

## Detailed tracing

The opt-in Rust detailed trace emits versioned JSON Lines with event IDs,
causal links, action scopes, damage metadata, resource changes, status changes
and exact turn timing ratios. Normal rating runs do not retain these records.

The trace remains a partial implementation of the Event and Tag Standard.
Status changes are sampled at action boundaries, so intermediate changes and
same-value refreshes can be missed. Status source attribution can be inferred
from the current action. A complete mechanic registry, strict schema validation,
all lifecycle events, and all required damage and timing metadata remain open.
Ratings still use simulator counters rather than being derived from the log.

Print an example with

```sh
cargo run --release --offline --manifest-path reborn/Cargo.toml --example detailed_trace -- 42
```

## Persistent cache

Rust rating runs support an optional SQLite cache of win counts for exact
configurations and seed chunks. Keys incorporate equipment, team, enemy lineup,
profile, seeds, cache schema, the compiled Rust library and adapter code.
A changed library or adapter invalidates previous entries. Different chunk
boundaries may reduce cache hits. The cache stores aggregate counts, not traces.

```sh
cargo build --release --offline --manifest-path reborn/Cargo.toml --lib
python3 reborn/run_rating.py --seeds 1000 --workers 8 --cache-path /tmp/reborn-cache.sqlite3
```

## Verification

- Rust release tests passed, with 61 unit tests and 10 integration tests.
- Clippy passed with warnings treated as errors. Reference fixture checks and
  Python regression tests passed.
- The cross-engine distribution probe compared 81 cells at 300 seeds per cell,
  or 24,300 battles per engine. Mean absolute win-rate difference was 0.869
  percentage points and mean signed Rust-minus-Python difference was -0.095
  points. One of 81 approximate unadjusted 95% intervals excluded zero.
  Different random generators are used. These checks do not establish
  equivalence across all teams and loadouts.
- The full 1,000-seed rating run requested 28,080,000 battles. Deduplication
  reduced actual simulation to 27,459,000. An earlier uncached run took 43.531
  seconds. On the final build, cache population took 42.381 seconds and the warm
  run took 2.831 seconds with zero simulated battles. Character, rune and
  candidate results matched across runs.
  Timings are specific to the test environment.

Reports are in `Reports/reborn-parity-validated-300.json` and
`Reports/reborn-phase1-validated-1000.json.gz`. The earlier
`Reports/reborn-parity-audit-300.json` predates the fixes.

## Reproduce checks

```sh
cargo test --release --offline --manifest-path reborn/Cargo.toml
cargo clippy --offline --manifest-path reborn/Cargo.toml --all-targets -- -D warnings
python3 reborn/parity/generate_cases.py --check
python3 reborn/parity/rating_cases.py --check
python3 reborn/parity/compare_rating.py --seeds 300 --all-formations
```
