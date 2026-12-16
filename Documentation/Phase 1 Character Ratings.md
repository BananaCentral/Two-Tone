# Phase 1 Character Ratings

**Status** — Provisional expanded benchmark

## Results

The team of Soul, Dawn, Dylan and Luna completed 2,700 battles. The Base Mechanics reference team completed another 2,700. Each lineup used three action profiles and 100 paired seeds (0–99) per profile. The full output is in [phase1-expanded-ratings.json](../Reports/phase1-expanded-ratings.json).

| Character | Actual HPI | HPI quota | HPI score | Team win rate | Overall rating |
|---|---:|---:|---:|---:|---:|
| Soul | 81 | 50 | 81 | 30% | 56 |
| Luna | 69 | 50 | 69 | 30% | 50 |
| Dylan | 56 | 50 | 56 | 30% | 43 |
| Dawn | 47 | 50 | 47 | 30% | 39 |

## Encounter results

Each row contains 300 battles across the three profiles.

| Lineup | Wins | Reference HPI quota |
|---|---:|---:|
| 5 Monkeys | 292 | 135 |
| 5 Goblins | 217 | 74 |
| 5 Slimes | 300 | 135 |
| Tiger, Unicorn, Monkey | 0 | 8 |
| Tiger, Unicorn, Goblin | 0 | 8 |
| Tiger, Unicorn, Slime | 0 | 10 |
| Bear, Monkey, Goblin | 0 | 25 |
| Bear, Goblin, Slime | 0 | 26 |
| Bear, Slime, Monkey | 0 | 27 |

The team won 809 of 2,700 battles. The approximate paired-seed 95% interval for the aggregate win rate is 29.20%–30.72%.

## Method

The benchmark uses three lineups per tier, giving Grunts, Elites and Bosses equal weight. These are benchmark formations selected for coverage, with the listed order also determining Blast adjacency. The reference quota is the rounded mean of the nine lineup quotas. Actual HPI and win rates are averaged equally across lineups and profiles before rounding. The HPI score is `min(100, 50 × Actual HPI / quota)`. The overall rating averages the rounded HPI score and rounded win rate.

Mean unassigned HPI was 2.22 per battle. The attribution standard leaves credit unassigned when no individual source has a positive marginal.

## Interpretation

All four characters share the win rate because only one distinct four-character team exists. Every Elite and Boss lineup produced zero wins in this run. Early defeats also lower their reference quotas, so the combined scores depend strongly on encounter mix and reference survival time. The scores are provisional and do not establish individual win-rate contribution.

HPI attribution uses fixed-path estimates and preserves observed actions and targets. The controller spends all available SP when Soul chooses Enhance and targets the highest-Attack living ally with Dawn's support. The reference timeline uses shape-averaged single-target True Damage.

## Reproduce

Run `python rating_report.py` from the repository root. Run `python -m unittest -v` for tests. The previous Grunt-only output remains in [phase1-ratings.json](../Reports/phase1-ratings.json) as a historical snapshot.
