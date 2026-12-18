# Phase 1 Balanced Character Performance

## Synergy-selected team results

| Character | Rating | HPI | Win rate | Representative Rune build | Rune rating | Teams selected |
|---|---:|---:|---:|---|---:|---:|
| Dylan | 97 | 241 | 98% | 2 Eternal Sun + 2 Recycle | 96.49% | 5 |
| Luna | 95 | 229 | 98% | 2 Aftermath + 2 Eternal Sun | 96.94% | 5 |
| Soul | 92 | 212 | 98% | 2 Amplify + 2 Eternal Sun | 97.60% | 5 |
| Lily | 85 | 180 | 98% | 2 Aftermath + 2 Eternal Sun | 97.34% | 3 |
| Tsunade | 82 | 162 | 99% | 4 Dark Matter | 98.30% | 3 |
| Dawn | 73 | 120 | 98% | 4 Eternal Sun | 96.58% | 5 |
| Logan | 61 | 60 | 98% | 2 Eternal Sun + 2 Recycle | 97.34% | 3 |

## Method

The default run uses 25 seeds, nine enemy lineups and three action profiles. Up to five distinct four-person teams are selected per character using equal-count character synergy links. Each member receives a full or mixed Rune set selected using kit and teammate affinities. Main and substats follow the [Rune Synergy Standard](Rune%20Synergy%20Standard.md).

The current roster produces 14 unique teams. Character ratings combine HPI score and all-tier team win rate. The reference quota for this run is 125. Rune ratings average Elite and Boss win rates for the team contexts where a build was selected. The table shows the most frequently selected build for each character. Other selected builds and team loadouts are in the JSON report.

Selection uses declared affinities. The resulting build ratings describe observed performance in the selected teams. They do not establish the globally strongest build. Earlier reports used balanced stat rotations and single-wearer comparisons, so direct score comparisons include changes in methodology.

## Reproduce

Run `python phase1_balance_benchmark.py --workers 4 --view character`. Results are saved to [phase1-unified-balance.json](../Reports/phase1-unified-balance.json). Use `--from-report Reports/phase1-unified-balance.json --view runes` to display saved Rune results.

Use `--no-cache` for a fresh run. The cache tracks source versions and seeds. Use `--exhaustive-runes` for the earlier single-wearer comparison with standard teammate loadouts and balanced stats. The `--detailed-rune-hpi` option applies to that comparison.
