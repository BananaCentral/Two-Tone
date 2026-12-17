# Phase 1 Mixed Rune Sets

This snapshot predates the shared-team comparison. The unified suite records character and Rune metrics across the same four team contexts per character. Use `python phase1_balance_benchmark.py --from-report Reports/phase1-unified-balance.json --view runes` from the repository root to view the latest saved Rune results.

## Balanced 25-seed run

Seeds 0–24 cover nine lineups and three action profiles. The benchmark tests 72 configurations, including 24 full sets, 46 mixed sets and two controls, for 48,600 battles. Each ally equips four Runes with one 50% Main Stat and two 25% Substats. Stats rotate evenly across seeds.

One wearer changes sets at a time. Soul, Dawn, Dylan and Luna use the original team. Logan’s trials replace Luna with Logan and use a matching no-set control. Four matching Runes grant full strength. Two of each set grant half strength. Compare builds within each wearer’s team context.

## Best tested builds by wearer

The score averages Elite and Boss win rates equally. Full and mixed builds are selected separately. Differences are exploratory.

| Wearer | Best full | Win rate | Best mixed | Win rate | Mixed − full |
|---|---|---:|---|---:|---:|
| Soul | Eternal Sun | 50.67% | Dark Matter + Eternal Sun | 51.11% | +0.44 pp |
| Dawn | Eternal Sun | 53.56% | Dark Matter + Eternal Sun | 49.33% | -4.23 pp |
| Dylan | Eternal Sun | 50.67% | Aftermath + Eternal Sun | 50.89% | +0.22 pp |
| Luna | Dark Matter | 49.33% | Dark Matter + Eternal Sun | 50.44% | +1.11 pp |
| Logan | Unity | 61.33% | Amplify + Unity | 60.00% | -1.33 pp |

The [raw report](../Reports/phase1-rune-mixed-benchmark.json) includes paired seed intervals for mixed builds against their constituent full sets. Intervals are unadjusted for selection across many builds.

Run `python rune_mixed_benchmark.py --seed-count 25 --workers 4`.
