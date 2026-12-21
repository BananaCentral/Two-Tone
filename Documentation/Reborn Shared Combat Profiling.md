# Reborn Shared Combat Profiling

## Scope

Profiled all ten named kits individually, two team configurations and a synthetic timing-heavy configuration. This measures the current Rust combat engine. Rune effects, enemy kits and the full rating pipeline remain outside the implemented workload.

## Shared hotspots

| Fixture | Battles | Executable stacks | Leading attributed functions |
|---|---:|---:|---|
| Extended roster | 600,000 | 2,153 | `Battle::run` 19.6%, `resolve_targets` 18.8%, `Ratio::add` 13.4%, `Timeline::take_next` 9.6%, `Ratio::cmp` 6.3% |
| Soul, Dawn, Dylan, Luna mirror | 3,000,000 | 1,830 | `Battle::run` 30.9%, `resolve_targets` 25.8%, `new_with_mode` 9.2%, `ricochet_reaction` 7.8%, `character_attack` 5.4% |
| Synthetic timing effects | 600,000 | 2,407 | `Ratio::add` 16.8%, `Battle::run` 16.8%, `Timeline::take_next` 15.3%, `resolve_targets` 13.9%, `Ratio::cmp` 8.8% |

The extended roster uses Logan, Lily, Tsunade and Angel against Aurora, Shade, Soul and Luna. The timing fixture adds Advance, Delay, Speed, Slow and Stun. Timing-heavy workloads remain sensitive to exact arithmetic. Damage resolution is a useful next target across ordinary and timing-heavy battles.

## Individual kits

Each run uses one named kit in the first ally slot, with the same synthetic teammates and opponents, for one million battles. These percentages include all combat work, including the synthetic units. They cannot isolate the named kit's own CPU cost.

| Kit | Stacks | `Battle::run` | `resolve_targets` | Notable additional attribution |
|---|---:|---:|---:|---|
| Soul | 3,433 | 36.4% | 25.5% | `strike_hits` 8.2% |
| Dawn | 6,692 | 21.3% | 17.2% | `take_next` 13.2%, `Ratio::cmp` and `add` 9.0% each |
| Dylan | 2,836 | 30.1% | 19.2% | `strike_hits` 8.0% |
| Luna | 4,377 | 38.8% | 25.2% | `ricochet_reaction` 4.9% |
| Logan | 5,106 | 39.9% | 22.8% | `strike_hits` 9.6% |
| Lily | 3,055 | 39.9% | 25.3% | `strike_hits` 8.1% |
| Tsunade | 3,848 | 18.1% | 17.4% | `take_next` 13.8%, `Ratio::add` 11.4%, `cmp` 9.6% |
| Angel | 3,455 | 37.0% | 21.0% | `strike_hits` 8.7% |
| Aurora | 3,208 | 28.3% | 17.2% | `take_next` 8.1%, `Ratio::add` 7.8% |
| Shade | 4,203 | 33.3% | 19.5% | `strike_hits` 8.2% |

All runs completed with zero timing errors. The individual fixtures include turn limits, especially Dawn with 3,249. These are diagnostic workloads, and their win counts have no balance interpretation.

## Uninstrumented throughput

Three release trials per worker count, 200,000 battles per trial. Compilation and preparation excluded. Each fixture produced identical outcomes and turn counts across workers.

| Fixture | 1 worker median | 4 workers median | Limits |
|---|---:|---:|---:|
| Extended roster | 2.8509 s | 0.8661 s | 0 |
| Four-character mirror | 0.5008 s | 0.1644 s | 0 |
| Synthetic timing | 3.1695 s | 0.9503 s | 41 |

## Method and limitations

The Linux sampler requests a 2 ms CPU interval and attributes the first executable frame using debug symbols. Inlining places substantial work inside `Battle::run` and `resolve_targets`. Sampling overhead and host load affect results. Use uninstrumented runs for throughput comparisons. The signal-handler backtrace is best effort and is not guaranteed async-signal-safe.

```sh
bash reborn/profiling/profile.sh 600000 --roster --characters --timing
bash reborn/profiling/profile.sh 1000000 --kits
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --kit tsunade --battles 200000 --workers 4
```

## Next investigation

Measure targeting, effective defenses, critical rolls and per-target damage separately within `resolve_targets`. Check the cost of scanning shared status state and preserve RNG draw order, rounding and event traces in any optimization. Follow up with representative team fixtures and exact outcome comparisons.
