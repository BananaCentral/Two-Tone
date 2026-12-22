# Reborn hotspot optimization

## Changes

- Resolve ordinary 1.0× damage with an exact simplified Defense calculation.
- Carry only Physical and Magical Defense through damage resolution.
- Skip enemy Residue lookups for targets on the enemy side.
- Use a narrow exact-arithmetic path for small nonnegative timeline ratios, retaining the wide fallback.

## Validation

All 82 Rust tests and strict Clippy passed. The full 20-seed, 7×7 benchmark produced identical report fields apart from elapsed time. A native comparison also matched all 810,000 individual outcomes across three teams, nine enemy formations and three action profiles.

## Timing

The native comparison alternated baseline and optimized libraries over three rounds. Each round ran 810,000 battles serially.

| Version | Round times (s) | Median (s) |
|---|---|---:|
| Baseline | 7.873, 7.236, 7.765 | 7.765 |
| Optimized | 7.000, 7.156, 7.608 | 7.156 |

Native median time decreased by 7.8%.

The full uncached 9-worker benchmark was also run in alternating order, with 20 seeds split into selection and scoring, and 7×7 builds.

| Version | Round times (s) | Median (s) |
|---|---|---:|
| Baseline | 11.877, 9.516 | 10.697 |
| Optimized | 9.696, 8.863 | 9.280 |

The full-run result is noisy with two rounds per version. Earlier unpaired runs ranged from 7.632 to 9.275 seconds across both versions. More repetitions on a stable host are needed to establish a reliable end-to-end gain.
