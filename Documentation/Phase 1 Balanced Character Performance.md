# Phase 1 Balanced Character Performance

## Synergy-selected team results

| Character | Rating | HPI | Win rate | Representative winning Rune build | Rune rating | Teams selected |
|---|---:|---:|---:|---|---:|---:|
| Dylan | 94 | 208 | 87% | 4 Eternal Sun | 78.78% | 5 |
| Logan | 94 | 241 | 88% | 2 Recycle + 2 Unity | 82.82% | 5 |
| Soul | 94 | 204 | 87% | 4 Amplify | 82.34% | 5 |
| Dawn | 93 | 192 | 86% | 2 Eternal Sun + 2 Unity | 78.53% | 5 |
| Luna | 93 | 220 | 85% | 2 Aftermath + 2 Eternal Sun | 81.44% | 5 |
| Tsunade | 89 | 167 | 90% | 2 Aftermath + 2 Dark Matter | 83.11% | 5 |
| Lily | 85 | 157 | 86% | 4 Eternal Sun | 81.93% | 5 |

## Method

The full run uses 25 seeds, nine enemy lineups and three action profiles. Up to five four-person teams are selected per character. Each wearer tests up to five full or mixed Rune builds with up to three equal-value stat allocations per build.

Character ratings pool the winning combination from each formation. Rune ratings reuse those battles and pool Elite/Boss wins for each build's highest-rated stat allocation in each tested formation. Builds can have different formation coverage. The table shows the most frequently winning build and its rating in winning contexts.

The run used 504 unique team loadouts and 340,200 scored battles. The other three allies retain their recommended loadouts during each comparison. Selection and scoring use the same seeds, so scores can be optimistic. Winning builds are not jointly resimulated.

## Reproduce

Run `python phase1_balance_benchmark.py --view character`. Results are saved to [phase1-unified-balance.json](../Reports/phase1-unified-balance.json). Use `--from-report Reports/phase1-unified-balance.json --view runes` to display saved Rune results.

Use `--no-cache` for a fresh run. The cache tracks source versions and seeds. Use `--exhaustive-runes` for the earlier single-wearer comparison with standard teammate loadouts and balanced stats. The `--detailed-rune-hpi` option applies to that comparison.

## Cold-run performance

The full benchmark uses compact attribution events, exact integer rounding, cached Defense factors and precomputed equipped stats. Shadow traces retain the events needed for control attribution. The benchmark skips the redundant full-damage replay check after recording applied damage. The regular battle API still verifies replays by default.

On the same eight-worker environment, the 340,200-battle cold run took 246.83 seconds, down from 394.42 seconds. The full report matched the earlier report exactly. A warm run took 1.07 seconds.
