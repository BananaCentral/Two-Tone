# Phase 1 Mixed Rune Sets

**Historical results** — This report used the previous two-stat Rune system. Rerun with the new Main Stat and Substats for current results.

**Historical benchmark** — The results below used 50 seeds. The current routine default is 25; use `--seed-count 50` to reproduce the seed count.

**Status** — Provisional comparison using the Phase 1 Rune timing assumptions

All allies equip four HP + Speed Runes. Each test changes the active sets on one eligible wearer. Four matching Runes grant 100% strength. Two of each set grant 50% strength for both. Other allies have no active sets.

The benchmark runs 50 paired seeds, nine enemy lineups and three action profiles with HPI enabled. It covers 15 full-set builds, 21 mixed builds and one control, for 49,950 battles.

## Best tested builds by wearer

The score is the team win rate averaged equally across Elite and Boss encounters. The best full and mixed builds are selected separately for each wearer. Grunt wins were 100% in all configurations.

| Wearer | Best full | Win rate | Best mixed | Win rate | Mixed − full |
|---|---|---:|---|---:|---:|
| Soul | Amplify | 43.00% | Amplify + Dark Matter | 41.78% | -1.22 pp |
| Dawn | Unity | 42.44% | Recycle + Unity | 42.33% | -0.11 pp |
| Dylan | Aftermath | 38.89% | Amplify + Aftermath | 37.78% | -1.11 pp |
| Luna | Dark Matter | 41.56% | Aftermath + Dark Matter | 38.11% | -3.44 pp |

## Interpretation

Soul rolls affordable Enhance counts with weights 40/30/20/10 for 1/3/5/7. Full sets lead the best mixed builds in this sample for each wearer. Results are exploratory and sensitive to the controller and fixed HP + Speed stats. Paired intervals are unadjusted for selecting among many builds.

The report includes mean HPI by actor and tier, individual lineup results, and paired comparisons of each mixed build against each constituent full set. Intervals use seed-level paired differences and are unadjusted for selecting among many builds. HPI uses fixed-path attribution and does not fully value defensive delay.

## Reproduce

Run `python rune_mixed_benchmark.py --workers 4`. See [the full report](../Reports/phase1-rune-mixed-benchmark.json) and [Phase 1 Rune Set timing assumptions](Phase%201%20Rune%20Set%20Performance.md).
