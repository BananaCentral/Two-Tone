# Phase 1 Rune Set Performance

## Revised formations, balanced 25-seed run

This run used the reduced Ultimate cost to calculate starting energy for Eternal Sun. Starting energy now uses the original cost. Eternal Sun results require a fresh run to reflect that correction.

Seeds 0–24 were run across nine lineups and three action profiles. The benchmark tested 39 configurations and completed 26,325 battles. Four Runes per ally rotate stat pairs across all five stats by seed. Each configuration changes one wearer’s set strength with matched stats and seeds.

Grunt groups contain five Grunts. Elite groups contain Tiger, Unicorn and two Grunts. Boss groups contain Bear, one Elite and two Grunts. The three Boss lineups use Tiger twice and Unicorn once.

## Full-strength examples

The table selects the wearer with the highest sum of Elite and Boss win rates for each set. These are exploratory team results.

| Set | Wearer | Grunts | Elites | Bosses |
|---|---|---:|---:|---:|
| No set | — | 100.00% | 11.56% | 0.89% |
| Amplify | Soul | 100.00% | 11.56% | 1.33% |
| Recycle | Dylan | 100.00% | 15.56% | 2.22% |
| Aftermath | Dylan | 100.00% | 11.56% | 1.33% |
| Unity | Dawn | 100.00% | 11.56% | 1.78% |
| Dark Matter | Soul | 100.00% | 14.22% | 2.22% |
| Eternal Sun | Soul | 100.00% | 13.33% | 0.89% |

## Eternal Sun

| Wearer | 2-piece Elites | 2-piece Bosses | 4-piece Elites | 4-piece Bosses |
|---|---:|---:|---:|---:|
| Soul | 12.89% | 0.89% | 13.33% | 0.89% |
| Dawn | 11.56% | 0.89% | 11.56% | 0.89% |
| Dylan | 11.56% | 0.44% | 11.56% | 0.89% |
| Luna | 11.56% | 0.89% | 12.89% | 0.44% |

## Interpretation

Boss encounters remain difficult in this sample. Low win rates limit the ability to distinguish sets. HPI uses fixed-path attribution and does not fully capture defensive utility. Previous reports used different formations and cannot isolate the effect of the formation change alone.

## Reproduce

Run `python rune_set_benchmark.py --seed-count 25 --workers 4`. The [raw report](../Reports/phase1-rune-set-benchmark.json) includes per-lineup and profile results and mean HPI by actor.
