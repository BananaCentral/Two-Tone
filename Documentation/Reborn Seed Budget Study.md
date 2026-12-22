# Reborn seed budget study

The study compared 12 total seed budgets against the validated 1,000-seed
Phase 1 report. Each budget was run five times with separate seed blocks.
Selection and scoring each received half the seeds. Blocks were nested across
budgets for a paired comparison and did not overlap the reference seeds.

For screening, the proposed criteria are mean character and Rune rating error
at most 2 percentage points each, mean build regret at most 1 point, and at
least two reference top-three characters in every repeat. The smallest tested
budget meeting these criteria was 24 total seeds. This is a screening rule of
thumb based on five repeats, not a statistical guarantee.

| Total seeds | Character error | Rune error | Mean build regret | Top three overlap |
|---:|---:|---:|---:|---|
| 10 | 2.50 pp | 1.78 pp | 1.48 pp | 2–3 |
| 16 | 2.00 pp | 1.82 pp | 1.08 pp | 2–3 |
| 20 | 2.03 pp | 1.61 pp | 0.93 pp | 2–3 |
| 24 | 1.82 pp | 1.52 pp | 0.94 pp | 2–3 |
| 36 | 1.52 pp | 1.36 pp | 0.65 pp | 2–3 |
| 40 | 1.68 pp | 1.49 pp | 0.52 pp | 2–3 |
| 80 | 0.78 pp | 0.80 pp | 0.31 pp | 3 |
| 160 | 0.63 pp | 0.64 pp | 0.17 pp | 3 |

Errors are mean absolute differences in win-rate percentage points across
characters or shared Rune rating keys, averaged over repeats. Build regret is
the reference selection win rate of its preferred candidate minus that of the
small run's chosen build and stat total, averaged over wearer formations.
At 24 seeds, exact build and stat-total agreement was 37.7%. The reference
itself is an estimate.

Use 24 seeds for preliminary screening, and 80 or more to confirm close choices.
These measurements cover Phase 1 content. Recheck after Phase 2 is added.
No default seed count was changed.

Raw repeat results are in `Reports/reborn-seed-budget-study.json`. To reproduce
with the release library built, run

```sh
cargo build --release --offline --manifest-path reborn/Cargo.toml --lib
python3 reborn/study_seed_budget.py --output /tmp/reborn-study.json
```
