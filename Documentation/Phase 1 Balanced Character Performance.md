# Phase 1 Balanced Character Performance

The published results predate Dawn’s 80-energy, single-ally Investment. Rerun for current ratings.


## Main Stat and Substat run

Seeds 0–24, nine lineups, three action profiles and all five four-character teams. The run completed 3,375 character battles and 675 reference battles. Each character appears in four teams (2,700 battles). All lineups and profiles have equal weight.

Each character equips four matching Runes with one 50% Main Stat and two 25% Substats each. Main and substats rotate across all five stats by seed. Loadouts are fixed for this comparison.

| Character | Rune set | Actual HPI | Quota | HPI score | Win rate | Overall |
|---|---|---:|---:|---:|---:|---:|
| Dylan | Aftermath | 158 | 125 | 63 | 78% | 71 |
| Logan | Unity | 154 | 125 | 62 | 80% | 71 |
| Soul | Amplify | 139 | 125 | 56 | 80% | 68 |
| Dawn | Unity | 132 | 125 | 53 | 78% | 66 |
| Luna | Dark Matter | 119 | 125 | 48 | 78% | 63 |

## By encounter tier

Win rates are averaged over the four teams containing each character. Characters on the same team share the same battle outcome.

| Character | Grunts | Elites | Bosses |
|---|---:|---:|---:|
| Dylan | 100% | 79% | 56% |
| Logan | 100% | 83% | 57% |
| Soul | 100% | 81% | 59% |
| Dawn | 100% | 78% | 55% |
| Luna | 100% | 78% | 56% |

## Interpretation

HPI uses fixed-path attribution and incompletely represents defensive utility. Overall ratings combine rounded HPI score and team win rate. The Boss lineups contain Tiger twice and Unicorn once. Results depend on the fixed Rune loadouts and team context.

Run `python balanced_rating_benchmark.py --seed-count 25 --workers 4`. See the [raw report](../Reports/phase1-balanced-character-ratings.json) for team and lineup results.
