# Reborn Phase 1 Profiling

**Date:** 2026-12-21  
**Baseline:** `20fc74a`  
**Scope:** Uncached Rust combat execution on the `--roster` fixture

## Findings

The largest identifiable costs are damage resolution and exact scheduling. The timing functions Ratio::add, Clock::update_due and Timeline::take_next account for approximately 35.6% of sampled executable frames combined. Battle::resolve_targets accounts for 17.5%. Battle::run accounts for 17.4%, including work inlined into the main loop.

| Innermost attributed function | Samples | Share |
|---|---:|---:|
| Battle::resolve_targets | 448 | 17.5% |
| Battle::run | 446 | 17.4% |
| Ratio::add | 426 | 16.6% |
| Clock::update_due | 277 | 10.8% |
| Timeline::take_next | 211 | 8.2% |
| character_attack | 101 | 3.9% |
| Battle::strike_hits | 99 | 3.9% |
| ricochet_reaction | 89 | 3.5% |
| extended_after_attack | 82 | 3.2% |
| Other | 383 | 15.0% |

The profile captured 2,562 executable stacks over 600,000 battles on one worker. Attribution is approximate because Rust inlines functions and the sampler adds overhead. Percentages are exclusive, rounded, and describe this fixture only.

## Uninstrumented cold runs

The fixture uses Logan, Lily, Tsunade and Angel against Aurora, Shade, Soul and Luna. Compilation and preparation are excluded. Each trial uses seeds 0–199,999.

| Workers | Five elapsed trials | Median | Battles/s at median |
|---|---|---:|---:|
| 1 | 2.9556, 3.0999, 3.0132, 2.9639, 3.1628 s | 3.0132 s | 66,375 |
| 4 | 0.9927, 0.9554, 0.9856, 0.9621, 0.9669 s | 0.9669 s | 206,858 |

Four workers were 3.12× as fast by median. Both counts produced 195,865 ally wins, 6,217,672 turns and zero limits or errors. A separate million-battle run with four workers took 4.8608 seconds, with 979,104 wins, three turn limits and zero errors. Host load affects elapsed time.

The profiled 600,000-battle run reached the 500-turn limit at seed 558563. With a 5,000-turn limit that seed ended in an ally win at turn 552. The original limit remains unchanged. Ratings should account for limits explicitly.

## Method

The Linux/glibc sampler requests a 2 ms CPU timer and captures backtraces. A release build includes debug symbols and frame pointers and uses a fixed executable address layout. The first executable frame is symbolized with inline information and attributed to the innermost project function where available. The 600,000-battle instrumented run took 10.54 seconds and had one limit, zero timing errors and 18,655,714 turns. Use uninstrumented runs for throughput.

The signal-handler backtrace is best effort and is not guaranteed async-signal-safe. Use this diagnostic locally on Linux, with GCC, binutils, Python 3 and Cargo installed.

```sh
bash reborn/profiling/profile.sh 600000
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --roster --battles 200000 --workers 4
```

## Next investigation

Measure the cost of fraction addition and readiness updates during Action Advance, Delay and Speed changes. Compare any changes against the existing exact scheduler and the wide fallback using matching seeds and traces. Then examine damage resolution, including defense, critical chance and effect dispatch. The fixture is asymmetric and cannot establish character balance or full legacy rating throughput.
