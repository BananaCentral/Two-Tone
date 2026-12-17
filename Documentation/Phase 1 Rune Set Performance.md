# Phase 1 Rune Set Performance

## Main Stat and Substat run

Seeds 0–24 were run across nine lineups and three action profiles. The benchmark tested 39 configurations and completed 26,325 battles. Four Runes per ally rotate one 50% Main Stat and two 25% Substats across the five stats by seed. Each configuration changes one wearer’s set strength with matched stats and seeds.

Grunt groups contain five Grunts. Elite groups contain Tiger, Unicorn and two Grunts. Boss groups contain Bear, one Elite and two Grunts. The three Boss lineups use Tiger twice and Unicorn once.

## Full-strength examples

The table selects the wearer with the highest sum of Elite and Boss win rates for each set. These are exploratory team results.

| Set | Wearer | Grunts | Elites | Bosses |
|---|---|---:|---:|---:|
| No set | — | 100.00% | 62.22% | 26.22% |
| Amplify | Dylan | 100.00% | 65.33% | 31.11% |
| Recycle | Dylan | 100.00% | 64.00% | 28.89% |
| Aftermath | Dylan | 100.00% | 65.33% | 29.78% |
| Unity | Dawn | 100.00% | 68.00% | 27.11% |
| Dark Matter | Luna | 100.00% | 67.11% | 30.22% |
| Eternal Sun | Dylan | 100.00% | 65.78% | 35.56% |

## Eternal Sun

| Wearer | 2-piece Elites | 2-piece Bosses | 4-piece Elites | 4-piece Bosses |
|---|---:|---:|---:|---:|
| Soul | 64.00% | 27.11% | 68.89% | 32.44% |
| Dawn | 62.22% | 25.78% | 66.67% | 26.22% |
| Dylan | 63.56% | 33.78% | 65.78% | 35.56% |
| Luna | 64.89% | 26.67% | 68.89% | 28.00% |

## Method

Eternal Sun reduces cost by 10 or 20 and preserves starting energy based on the original cost. HPI uses fixed-path attribution and incompletely captures defensive utility. Previous reports used the two-stat Rune system.

Run `python rune_set_benchmark.py --seed-count 25 --workers 4`. The [raw report](../Reports/phase1-rune-set-benchmark.json) includes per-lineup and profile results and mean HPI by actor.
