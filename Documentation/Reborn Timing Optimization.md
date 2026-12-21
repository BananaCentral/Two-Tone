# Reborn Timing Optimization

**Baseline:** `20fc74a`  
**Scope:** Exact scheduling in the Phase 1 `--roster` fixture

## Changes

- Schedule the next ordinary turn directly from its exact deadline and reciprocal Speed.
- Shift a future deadline directly when Action Advance or Delay leaves the unit in the future. Keep the original reference time and accumulated progress until synchronization is needed.
- Preserve the general synchronization path for immediately ready turns, zero Speed and arithmetic failures.
- Fast-path equal denominators and trivial ratio operations. The arbitrary-precision replay remains available.

## Matched cold measurements

Five alternating trials per version and worker count, 200,000 battles per trial, seeds 0–199,999. Compilation and preparation are excluded.

| Workers | Baseline median | Updated median | Speedup |
|---|---:|---:|---:|
| 1 | 3.2787 s | 3.1090 s | 1.05× |
| 4 | 1.0121 s | 0.9197 s | 1.10× |

All trials produced 195,865 ally wins, 6,217,672 turns, zero limits and zero errors.

A separate million-battle, four-worker comparison took 4.7266 s before and 4.4525 s after. Both produced 979,104 wins, three limits, zero errors and 31,093,074 turns. Host load affects these timings. This fixture covers combat execution and does not measure full rating throughput.

## Verification

Debug and release tests and Clippy passed. A randomized scheduler test compares deadline shifts with the original synchronized implementation over 7,000 operations, including Speed changes, immediate turns and negative progress.

Separate release builds of the baseline and updated engine produced matching hashes of outcomes and turns across 300,000 battles and matching complete event traces across 3,606 battles in three configurations. The trace comparison includes the timing-overflow and turn-limit regression seeds.

## Follow-up profile

A 400,000-battle Linux sample attributed 14.2% of executable frames to Ratio::add, 9.6% to Timeline::take_next, 6.0% to Ratio::cmp, 3.9% to Timeline::adjust and 1.2% to Clock::update_due. Damage resolution accounted for 18.4%. Sampling and inlining limit direct comparisons of individual percentages.

The next candidate is exact ratio comparison and addition. Measure a representative workload and verify traces before retaining further changes.
