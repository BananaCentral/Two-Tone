# Phase 1 Mixed Rune Sets

## Balanced 25-seed run

Seeds 0–24 cover nine lineups and three action profiles. The benchmark tests 56 configurations, including 19 full sets, 36 mixed sets and one control, for 37,800 battles. Each ally equips four Runes with one 50% Main Stat and two 25% Substats. Stats rotate evenly across seeds.

One wearer changes sets at a time in the Soul, Dawn, Dylan and Luna team. Four matching Runes grant full strength. Two of each set grant half strength. Logan is outside this Rune-set comparison.

## Best tested builds by wearer

The score averages Elite and Boss win rates equally. Full and mixed builds are selected separately. Differences are exploratory.

| Wearer | Best full | Win rate | Best mixed | Win rate | Mixed − full |
|---|---|---:|---|---:|---:|
| Soul | Eternal Sun | 50.67% | Dark Matter + Eternal Sun | 51.11% | +0.44 pp |
| Dawn | Eternal Sun | 53.56% | Dark Matter + Eternal Sun | 49.33% | -4.23 pp |
| Dylan | Eternal Sun | 50.67% | Aftermath + Eternal Sun | 50.89% | +0.22 pp |
| Luna | Dark Matter | 49.33% | Dark Matter + Eternal Sun | 50.44% | +1.11 pp |

The [raw report](../Reports/phase1-rune-mixed-benchmark.json) includes paired seed intervals for mixed builds against their constituent full sets. Intervals are unadjusted for selection across many builds.

Run `python rune_mixed_benchmark.py --seed-count 25 --workers 4`.
