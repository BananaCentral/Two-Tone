# Reborn Timing Profiling

**Status:** Initial profile and arithmetic optimization  
**Scope:** Synthetic Rust prototype, release mode

## Findings

The timing-heavy fixture spent about 78% of sampled stacks inside or below the timing module (755 of 967 samples). Wide integer division and remainder helpers accounted for approximately 44% of samples by the first executable frame. Inlining limits the precision of function attribution.

The environment denied access to Linux perf events. Sampling used a temporary Linux/glibc SIGPROF backtrace collector, a requested 2 ms CPU timer, frame pointers and debug symbols. Sampling adds overhead. These figures indicate where to investigate and should not be treated as exact CPU accounting.

## Change

Common small rational operations now use checked 64-bit arithmetic. Values that do not fit use the existing checked 128-bit path. Timing remains exact and overflow is reported. Tests compare narrow operations against a wide reference.

The benchmark now accepts `--exact-timeline` to force the dynamic scheduler on the same fixed-Speed fixture. This is a diagnostic option. Normal fixed-Speed battles retain their existing fast path.

## Measurements

Release builds, one worker, 20,000 battles per trial, three trials per version. Baseline uses the previous timing arithmetic with the same diagnostic flag. Times include simulation and result collection, excluding compilation and preparation.

| Fixture | Baseline seconds | Updated seconds | Median change |
|---|---|---|---|
| Timing effects | 1.481, 2.330, 1.128 | 2.575, 1.071, 1.128 | 1.481 s to 1.128 s |
| Fixed fixture, forced exact timeline | 1.647, 1.993, 1.137 | 2.773, 0.771, 1.304 | 1.647 s to 1.304 s |

Host load varied considerably. The median timing-effects run was about 1.31 times as fast in this small sample. Results and total turns matched across versions for both fixtures. More controlled measurements are needed to establish a stable speedup.

A second sampled timing-heavy run still showed rational addition and comparison as prominent costs. Further work should target these operations after profiling real character kits.

## Reproduce the matched scheduler comparison

```sh
cargo build --release --manifest-path reborn/Cargo.toml --offline
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 20000 --workers 1
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 20000 --workers 1 --exact-timeline
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 20000 --workers 1 --timing
```

Compare multiple alternating trials on the same machine. The first two commands that execute battles use identical inputs. The timing-effects fixture changes abilities and can produce a different number of turns.

## Verification

Debug and release tests and Clippy pass. Tests cover wide arithmetic fallback, exact ratios, timing behavior, and per-seed agreement between fixed and exact scheduling. Full roster and legacy parity remain outstanding.
