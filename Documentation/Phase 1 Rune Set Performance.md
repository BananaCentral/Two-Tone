# Phase 1 Rune Set Performance

## Balanced 25-seed run

The benchmark ran seeds 0–24 across nine lineups and three action profiles. It tested 39 configurations and completed 26,325 battles. Every ally equipped four Runes. Stat pairs rotated across the five stats by seed, giving each stat equal representation over the sample. Each configuration changed one wearer’s set strength while keeping stat bonuses and seeds matched.

The table selects the full-strength wearer with the highest sum of Elite and Boss win rates for each set. These are team results and the wearer selections are exploratory.

| Set | Wearer | Grunts | Elites | Bosses |
|---|---|---:|---:|---:|
| No set | — | 100.00% | 10.67% | 30.22% |
| Amplify | Soul | 100.00% | 14.67% | 32.89% |
| Recycle | Luna | 100.00% | 13.33% | 31.56% |
| Aftermath | Dylan | 100.00% | 14.67% | 34.22% |
| Unity | Dawn | 100.00% | 9.33% | 36.00% |
| Dark Matter | Soul | 100.00% | 15.11% | 36.00% |
| Eternal Sun | Luna | 100.00% | 14.67% | 30.22% |

## Eternal Sun

| Wearer | 2-piece Elites | 2-piece Bosses | 4-piece Elites | 4-piece Bosses |
|---|---:|---:|---:|---:|
| Soul | 13.33% | 30.22% | 13.33% | 31.11% |
| Dawn | 10.67% | 30.22% | 10.67% | 30.22% |
| Dylan | 10.67% | 28.89% | 10.67% | 28.89% |
| Luna | 13.33% | 31.11% | 14.67% | 30.22% |

Eternal Sun reduces Ultimate cost by 10 or 20. Starting energy is 40% of the reduced cost. Small differences in win rate should be treated cautiously. Grunts were won in every configuration.

## Method and reproduction

Both strengths and all eligible wearers were tested. Cooldowns block the next N full wearer turns, including stunned turns. Eternal Sun has no cooldown. HPI is recorded using fixed-path attribution and does not fully capture defensive utility.

Run `python rune_set_benchmark.py --seed-count 25 --workers 4`. The full report is [phase1-rune-set-benchmark.json](../Reports/phase1-rune-set-benchmark.json), including per-lineup and profile results and mean HPI by actor.
