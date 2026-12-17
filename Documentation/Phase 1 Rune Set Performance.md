# Phase 1 Rune Set Performance

**Historical benchmark** — The results below used 50 seeds. The current routine default is 25; use `--seed-count 50` to reproduce the seed count.

**Status** — Provisional benchmark using the draft cooldown timing

All allies equip four HP + Speed Runes. Each configuration changes one wearer’s set strength while keeping stat bonuses fixed. The control has no active sets. The benchmark tests every eligible wearer at 50% and 100% strength, with HPI enabled.

Each configuration runs 50 paired seeds across nine lineups and three action profiles (1,350 battles). There are 31 configurations and 41,850 battles in total.

## Full-strength examples

For each set, the row shows the eligible wearer with the highest average Elite/Boss win rate. These are exploratory selections across wearers.

| Set | Wearer | Grunts | Elites | Bosses |
|---|---|---:|---:|---:|
| No set | — | 100.00% | 27.78% | 36.89% |
| Amplify | Soul | 100.00% | 40.89% | 45.11% |
| Recycle | Luna | 100.00% | 36.00% | 41.78% |
| Aftermath | Dylan | 100.00% | 34.67% | 43.11% |
| Unity | Dawn | 100.00% | 40.00% | 44.89% |
| Dark Matter | Luna | 100.00% | 35.56% | 47.56% |

## Interpretation

All builds won every Grunt battle, so Elites and Bosses provide the more useful comparison. Results depend on the tested team, wearer, HP + Speed stats, action policy and encounter mix. Close differences may reflect sampling variation. These win rates are team outcomes, not individual win-rate contributions.

The full report includes both strengths, all eligible wearers, per-profile wins and mean HPI by actor for each tier. HPI uses fixed-path attribution and does not fully value defensive delay effects.

## Timing assumptions

Cooldowns block the next one or two full wearer turns, including stunned turns, and do not consume the activation turn. Half strength keeps the same cooldown and rounds Unity to 13%. Recycle starts cooldown only after restoring at least one SP. Aftermath starts cooldown on the triggering Skill even if Echo has no living recipients. These details remain subject to design approval.

## Reproduce

Run `python rune_set_benchmark.py --workers 4`. Use `--seed-count` and `--start-seed` to change the sample. The full output is [phase1-rune-set-benchmark.json](../Reports/phase1-rune-set-benchmark.json).
