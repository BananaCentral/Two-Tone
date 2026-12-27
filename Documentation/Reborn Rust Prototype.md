# Two-Tone Reborn Rust Prototype

**Status:** Historical experimental v0.1

See [Phase 1 Combat Mechanics](Reborn%20Phase%201%20Combat%20Mechanics.md) for the current roster, dependencies and verification.

**Location:** `reborn/`

## What runs

The dependency-free Rust crate implements seeded, headless battles for teams of one to four units per side. It prepares immutable specs once and stores mutable battle state in a fixed-size array.

The prototype supports turn ordering with Speed changes, Action Advance and Delay, Stun, shared Skill Points, energy and ultimates, single/Blast/AoE strikes, damage shared across targets, Physical/Magical/Mixed/True damage, critical hits, team healing and shields, and charge-limited allied follow-ups. Tracing uses the same resolution path as outcome-only simulation.

The runner executes independent seeds on scoped threads and returns results in seed order. The bounded in-memory result cache compares complete prepared inputs and seeds. Changed inputs invalidate matching entries automatically. When full, the cache clears on a request with missing results. The cache is process-local. Bump the rules or RNG version when their behavior changes. Persistent cache identities will also need an engine version.

## Toolchain setup

The pinned compiler and components are defined in `rust-toolchain.toml`.
For a fresh workspace, run from the repository root

```sh
python3 reborn/rust_toolchain.py setup
python3 reborn/rust_toolchain.py run -- python3 reborn/check_change.py
```

The helper reuses an installed pinned toolchain or installs Rust, Cargo,
rustfmt and Clippy under the ignored `.rust-tools/` directory. It uses the
official Rust distribution server and verifies the rustup installer checksum.
Set `TWOTONE_RUST_HOME` to place the local toolchain elsewhere. Each
`run` invocation sets the toolchain environment for its child command.

For a preinstalled environment, open the repository using the development
container in `.devcontainer/`. Its image contains the pinned Rust version.
The hosted workspace must support development containers to use this image.
Update the Dockerfile tag when changing the pinned version.

Cargo dependencies are vendored. Run checks from the repository root so
Cargo reads `.cargo/config.toml` and can build offline after setup. Network
access is needed for a first toolchain installation or container build.
`reborn/check_change.py` reports missing tools before starting tests.

The parity fixtures use the historical Python timing model. Rust tests select
that model explicitly for those comparisons. Speed Efficiency has separate
boundary, modifier, trace and scheduler tests.

## Run

From the repository root

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 100000 --workers 4
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 10000 --workers 4 --incremental
```

The benchmark uses synthetic teams. The incremental demonstration shows a repeated configuration and a changed participating unit. Unchanged configurations in a larger workload can still reuse their entries.

## Scope and limitations

This is an engine slice. It has no complete character or Rune roster, team selection, full rating pipeline, persistent cache, general timed statuses, or general reaction queue. Turn effects are covered in [Reborn Turn Mechanics Implementation](Reborn%20Turn%20Mechanics%20Implementation.md). The prototype uses formation index to break exact turn ties and a simple policy that spends SP on skills when available. Ultimates are checked in formation order before each turn opportunity. Follow-ups use a simplified charge rule. Initial enemy energy is zero. These choices require alignment with the complete rules before production ratings.

The current trace is a compact debugging record. The full Event and Tag Standard remains to be implemented. A turn limit returns `Limit` and must be handled explicitly by evaluation. The engine has not been validated against the full legacy simulator.

## Initial measurements

Measured in the development environment using an optimized release build, 100,000 synthetic battles, seeds 0 through 99,999, and a 500-turn limit. Timing includes simulation, thread setup and result collection. It excludes compilation and preparation.

| Workers | Three elapsed trials |
|---|---|
| 1 | 6.039 s, 2.381 s, 2.055 s |
| 4 | 2.152 s, 1.718 s, 1.298 s |

Both worker counts produced 84,709 ally wins, 3 limits and 6,849,426 total turns. Timings varied substantially across trials. These measurements describe this synthetic workload and environment only. They do not establish a speedup over the legacy full benchmark.

In a separate 10,000-seed demonstration, repeating the configuration reused 10,000 results. Changing a participating unit required 10,000 new simulations for that configuration.

## Verification and next steps

Debug and release tests cover damage examples, input validation, exact fixed-Speed ordering, shield and follow-up behavior, deterministic randomness, trace consistency, parallel consistency and cache invalidation. Clippy passes with warnings denied.

Next, implement the remaining status mechanics, port representative real character kits, compare controlled cases with the written standards and legacy engine, then measure an equivalent full rating workload. Add persistent dependency-aware caching only after validating incremental results against cold runs.
