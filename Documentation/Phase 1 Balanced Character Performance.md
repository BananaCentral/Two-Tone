# Phase 1 Balanced Character Performance


## Main Stat and Substat run

Seeds 0–24, nine lineups, three action profiles and all five four-character teams. The run completed 3,375 character battles and 675 reference battles. Each character appears in four teams (2,700 battles). All lineups and profiles have equal weight.

Each character equips four matching Runes with one 50% Main Stat and two 25% Substats each. Main and substats rotate across all five stats by seed. Loadouts are fixed for this comparison.

| Character | Rune set | Actual HPI | Quota | HPI score | Win rate | Overall |
|---|---|---:|---:|---:|---:|---:|
| Logan | Unity | 165 | 125 | 66 | 79% | 73 |
| Dylan | Aftermath | 158 | 125 | 63 | 77% | 70 |
| Soul | Amplify | 145 | 125 | 58 | 78% | 68 |
| Luna | Dark Matter | 121 | 125 | 48 | 76% | 62 |
| Dawn | Unity | 105 | 125 | 42 | 76% | 59 |

## By encounter tier

Win rates are averaged over the four teams containing each character. Characters on the same team share the same battle outcome.

| Character | Grunts | Elites | Bosses |
|---|---:|---:|---:|
| Logan | 100% | 81% | 55% |
| Dylan | 100% | 79% | 53% |
| Soul | 100% | 79% | 55% |
| Luna | 100% | 77% | 52% |
| Dawn | 100% | 76% | 50% |

## Interpretation

HPI uses fixed-path attribution and incompletely represents defensive utility. Overall ratings combine rounded HPI score and team win rate. The Boss lineups contain Tiger twice and Unicorn once. Results depend on the fixed Rune loadouts and team context.

Run `python balanced_rating_benchmark.py --seed-count 25 --workers 4`. See the [raw report](../Reports/phase1-balanced-character-ratings.json) for team and lineup results.
