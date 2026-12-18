# Phase 1 Rune Set Performance

This snapshot predates the shared-team comparison. The unified suite records character and Rune metrics across the same four team contexts per character. Use `python phase1_balance_benchmark.py --from-report Reports/phase1-unified-balance.json --view runes` from the repository root to view the latest saved Rune results.

The published results predate Dawn’s 80-energy, single-ally Investment. Rerun for current results.


## Main Stat and Substat run

Seeds 0–24 were run across nine lineups and three action profiles. The benchmark tested 39 configurations and completed 26,325 battles. Four Runes per ally rotate one 50% Main Stat and two 25% Substats across the five stats by seed. Each configuration changes one wearer’s set strength with matched stats and seeds.

Grunt groups contain five Grunts. Elite groups contain Tiger, Unicorn and two Grunts. Boss groups contain Bear, one Elite and two Grunts. The three Boss lineups use Tiger twice and Unicorn once.

## Full-strength examples

The table selects the wearer with the highest sum of Elite and Boss win rates for each set. These are exploratory team results.

| Set | Wearer | Grunts | Elites | Bosses |
|---|---|---:|---:|---:|
| No set | — | 100.00% | 62.22% | 27.56% |
| Amplify | Dylan | 100.00% | 65.33% | 32.89% |
| Recycle | Dylan | 100.00% | 64.00% | 30.22% |
| Aftermath | Dylan | 100.00% | 65.33% | 30.22% |
| Unity | Dawn | 100.00% | 68.00% | 29.33% |
| Dark Matter | Luna | 100.00% | 67.11% | 31.56% |
| Eternal Sun | Dawn | 100.00% | 71.11% | 36.00% |

## Eternal Sun

| Wearer | 2-piece Elites | 2-piece Bosses | 4-piece Elites | 4-piece Bosses |
|---|---:|---:|---:|---:|
| Soul | 64.00% | 28.00% | 68.89% | 32.44% |
| Dawn | 64.89% | 28.44% | 71.11% | 36.00% |
| Dylan | 63.56% | 34.22% | 65.78% | 35.56% |
| Luna | 64.89% | 28.00% | 68.89% | 28.89% |

## Method

The results above used the previous Eternal Sun cost reduction of 10 or 20. The current Rune reduces cost by 5 or 10 and restores 5 or 10 Energy after a Basic Attack or Skill. Starting Energy uses the original cost. HPI uses fixed-path attribution and incompletely captures defensive utility. Previous reports used the two-stat Rune system.

Run `python rune_set_benchmark.py --seed-count 25 --workers 4`. The [raw report](../Reports/phase1-rune-set-benchmark.json) includes per-lineup and profile results and mean HPI by actor.
