# Phase 1 Character Ratings

**Historical benchmark** — The results below used 50 seeds. The current routine default is 25; use `--seed-count 50` to reproduce the seed count.

**Status** — Provisional expanded benchmark

## Results

The team of Soul, Dawn, Dylan and Luna completed 1,350 battles. The Base Mechanics reference team completed another 1,350. Each lineup used three action profiles and 50 paired seeds (0–49) per profile. The full output is in [phase1-expanded-ratings.json](../Reports/phase1-expanded-ratings.json).

| Character | Actual HPI | HPI quota | HPI score | Team win rate | Overall rating |
|---|---:|---:|---:|---:|---:|
| Luna | 72 | 50 | 72 | 27% | 50 |
| Dylan | 67 | 50 | 67 | 27% | 47 |
| Soul | 56 | 50 | 56 | 27% | 42 |
| Dawn | 28 | 50 | 28 | 27% | 28 |

## Encounter results

Each row contains 150 battles across the three profiles.

| Lineup | Wins | Reference HPI quota |
|---|---:|---:|
| 5 Monkeys | 146 | 136 |
| 5 Goblins | 74 | 74 |
| 5 Slimes | 150 | 135 |
| Tiger, Unicorn, Monkey | 0 | 9 |
| Tiger, Unicorn, Goblin | 0 | 8 |
| Tiger, Unicorn, Slime | 0 | 9 |
| Bear, Monkey, Goblin | 0 | 25 |
| Bear, Goblin, Slime | 0 | 26 |
| Bear, Slime, Monkey | 0 | 27 |

The team won 370 of 1,350 battles. The approximate paired-seed 95% interval is 26.05%–28.77%.

## Method

The benchmark uses three lineups per tier, giving Grunts, Elites and Bosses equal weight. These are benchmark formations selected for coverage, with the listed order also determining Blast adjacency. The reference quota is the rounded mean of the nine lineup quotas. Actual HPI and win rates are averaged equally across lineups and profiles before rounding. The HPI score is `min(100, 50 × Actual HPI / quota)`. The overall rating averages the rounded HPI score and rounded win rate.

Mean unassigned HPI was 0.47 per battle. The attribution standard leaves credit unassigned when no individual source has a positive marginal.

## Interpretation

All four characters share the win rate because only one distinct four-character team exists. Every Elite and Boss lineup produced zero wins in this run. Early defeats also lower their reference quotas, so the combined scores depend strongly on encounter mix and reference survival time. The scores are provisional and do not establish individual win-rate contribution.

HPI attribution uses fixed-path estimates and preserves observed actions and targets. The controller rolls Soul’s Enhance count from the affordable 1, 3, 5 and 7 options after selecting Skill. Dawn targets the highest-Attack living ally. The reference timeline uses shape-averaged single-target True Damage.

## Reproduce

Run `python rating_report.py` from the repository root. Run `python -m unittest -v` for tests. The previous Grunt-only output remains in [phase1-ratings.json](../Reports/phase1-ratings.json) as a historical snapshot.
