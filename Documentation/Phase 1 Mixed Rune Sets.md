# Phase 1 Mixed Rune Sets

**Status** — Provisional comparison using the Phase 1 Rune timing assumptions

All allies equip four HP + Speed Runes. Each test changes the active sets on one eligible wearer. Four matching Runes grant 100% strength. Two of each set grant 50% strength for both. Other allies have no active sets.

The benchmark runs 50 paired seeds, nine enemy lineups and three action profiles with HPI enabled. It covers 15 full-set builds, 21 mixed builds and one control, for 49,950 battles.

## Best tested builds by wearer

The score is the team win rate averaged equally across Elite and Boss encounters. The best full and mixed builds are selected separately for each wearer. Grunt wins were 100% in all configurations.

| Wearer | Best full | Win rate | Best mixed | Win rate | Mixed − full |
|---|---|---:|---|---:|---:|
| Soul | Amplify | 39.00% | Amplify + Dark Matter | 38.67% | -0.33 pp |
| Dawn | Unity | 40.33% | Recycle + Unity | 37.11% | -3.22 pp |
| Dylan | Recycle | 36.22% | Amplify + Aftermath | 34.67% | -1.55 pp |
| Luna | Dark Matter | 39.67% | Recycle + Dark Matter | 35.33% | -4.33 pp |

## Interpretation

The controller rerolls Basic versus Skill after each Soul Enhance. Full sets lead the best mixed builds in these samples for all four wearers. The best mixed Dylan build is not paired against his best full set in the report's interval table, which compares constituent sets only.

These are exploratory selections across builds. Paired intervals are unadjusted for multiple comparisons. They do not establish a universal winner.

The report includes mean HPI by actor and tier, individual lineup results, and paired comparisons of each mixed build against each constituent full set. Intervals use seed-level paired differences and are unadjusted for selecting among many builds. HPI uses fixed-path attribution and does not fully value defensive delay.

## Reproduce

Run `python rune_mixed_benchmark.py --workers 4`. See [the full report](../Reports/phase1-rune-mixed-benchmark.json) and [Phase 1 Rune Set timing assumptions](Phase%201%20Rune%20Set%20Performance.md).
