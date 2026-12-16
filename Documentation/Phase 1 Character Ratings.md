# Phase 1 Character Ratings

**Status** — Historical Grunt benchmark, before the revised Phase 1 enemy passives

## Results

The four-character team completed 900 battles using seeds 0–99, three action profiles and three equally weighted Grunt lineups. The reference team completed another 900 battles. The full output is in [phase1-ratings.json](../Reports/phase1-ratings.json).

| Character | Actual HPI | HPI quota | HPI score | Team win rate | Overall rating |
|---|---:|---:|---:|---:|---:|
| Soul | 133 | 112 | 59 | 88% | 74 |
| Dawn | 82 | 112 | 37 | 88% | 63 |
| Dylan | 127 | 112 | 57 | 88% | 73 |
| Luna | 129 | 112 | 58 | 88% | 73 |

The team won 792 of 900 battles. The approximate paired-seed 95% interval for the aggregate win rate is 85.49%–90.51%. The lineup results were 292/300 against Monkeys, 200/300 against Goblins and 300/300 against Slimes.

## Calculation

The published reference quotas are 135 for Monkeys, 66 for Goblins and 135 for Slimes. Their equally weighted mean rounds to 112. Actual HPI is averaged equally across profiles and lineups before rounding. HPI scores use `min(100, 50 × Actual HPI / quota)`. The overall rating averages the rounded HPI score and rounded win rate, using the Value Standard for rounding.

Mean unassigned HPI was 5.15 per battle. These events have no positive individual marginal after removing one source at a time, so the attribution standard leaves them unassigned.

## Interpretation

Only one distinct four-character composition exists in the current roster. All four characters therefore share the team's win rate. These ratings describe this team's performance against the Phase 1 Grunts and cannot establish individual win-rate contribution or performance against Elites and Bosses.

The HPI attribution uses fixed-path estimates. Alternative actions, targets and changed enemy deaths are not simulated. The benchmark's controller spends all available SP on Soul's Enhance when choosing his skill, and targets the highest-Attack ally with Dawn's support. The reference timeline uses shape-averaged single-target True Damage. These choices affect comparisons.

## Reproduce

Run `python rating_report.py` from the repository root. Use `--seed-count` and `--start-seed` for development runs. Run `python -m unittest -v` for automated tests.

The report includes per-profile results and approximate paired-seed HPI intervals. Intervals describe sampling variation conditional on this benchmark and its estimated quota.
