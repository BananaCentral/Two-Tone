# Phase 1 Mixed Rune Sets

**Status** — Provisional comparison using the Phase 1 Rune timing assumptions

All allies equip four HP + Speed Runes. Each test changes the active sets on one eligible wearer. Four matching Runes grant 100% strength. Two of each set grant 50% strength for both. Other allies have no active sets.

The benchmark runs 50 paired seeds, nine enemy lineups and three action profiles with HPI enabled. It covers 15 full-set builds, 21 mixed builds and one control, for 49,950 battles.

## Best tested builds by wearer

The score is the team win rate averaged equally across Elite and Boss encounters. The best full and mixed builds are selected separately for each wearer. Grunt wins were 100% in all configurations.

| Wearer | Best full | Win rate | Best mixed | Win rate | Mixed − full |
|---|---|---:|---|---:|---:|
| Soul | Amplify | 73.56% | Amplify + Recycle | 74.22% | +0.67 pp |
| Dawn | Recycle | 70.89% | Recycle + Unity | 70.44% | -0.44 pp |
| Dylan | Recycle | 70.78% | Amplify + Recycle | 71.00% | +0.22 pp |
| Luna | Recycle | 72.78% | Recycle + Dark Matter | 72.22% | -0.56 pp |

## Interpretation

Soul’s Amplify + Recycle leads the tested builds by this measure. Its advantage over full Amplify is small and the paired approximate 95% interval is −0.56 to +1.90 percentage points. The best mixed versus best full comparisons for all four wearers have intervals crossing zero. Results are exploratory and do not establish a universal winner.

The report includes mean HPI by actor and tier, individual lineup results, and paired comparisons of each mixed build against each constituent full set. Intervals use seed-level paired differences and are unadjusted for selecting among many builds. HPI uses fixed-path attribution and does not fully value defensive delay.

## Reproduce

Run `python rune_mixed_benchmark.py --workers 4`. See [the full report](../Reports/phase1-rune-mixed-benchmark.json) and [Phase 1 Rune Set timing assumptions](Phase%201%20Rune%20Set%20Performance.md).
