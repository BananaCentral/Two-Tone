# Joint Performance Testing Standard

## Purpose

The default performance runner searches teams, Rune sets and stat allocations
together. Rankings use win rate only. The search is bounded and can miss the
global optimum.

## Search and validation

1. For each character, construct 216 deterministic initial configurations.
   The schedule visits all 120 legal teammate combinations and all 36 full
   and mixed Rune builds. Legal stat layouts are sampled from distinct
   allocations with unique main stats and the normal stat budget.
2. Run 20 matched battles per configuration. Keep 30 by win rate and 10
   diversity-oriented exploration candidates.
3. Refine those candidates with one-component and two-component mutations.
   Evaluate the shared 20-battle prefix and 40 additional battles. Cached
   prefix results can be reused. Choose the best discovered build for each of
   five distinct teams.
4. Validate the five selected builds on 300 fresh battles each by default.
   Average the five team win rates equally. Selection never uses these
   validation results.
5. For Rune ratings, test all 36 builds on the five selected teams and their
   selected stat layouts, using the same validation schedule. This measures
   Rune performance in those contexts. A Rune's best wearer is based on
   its pooled win rate across that wearer's five contexts.

Every candidate uses the same scenario and action-policy schedule. Half the
long-run weight goes to the three generic strengths and half to named enemy
lineups. All three action profiles are represented. Formation order rotates
through the four slots. Teammates are unequipped during search and validation,
so results describe the subject's equipment in that setting. The same seeds
are used across comparisons, although combat paths may diverge.

## Commands

Build the release library first, then run from the repository root.

```sh
python3 reborn/run_rating.py complete --workers 4 --output Reports/joint.json
python3 reborn/run_rating.py character --name dylan
python3 reborn/run_rating.py rune --name dylan
python3 reborn/run_rating.py teammates --name dylan
python3 reborn/run_rating.py stats --name dylan
python3 reborn/run_rating.py complete --no-cache
```

The teammates and stats commands show the joint search selections. The rune
command validates all builds in the selected contexts. The validation budget
can be changed with `--validation-battles`. Results and stages are cached
under versioned identities. Use `results --key KEY` to inspect cached stages.

## Interpretation and limitations

The search provides equal rules and budgets for every character. It samples
stat allocations and Rune/team pairings, so it cannot guarantee a globally
best build. A selected build can depend on the discovery seed schedule.
The automated action profiles still use the existing probabilistic policy.
The reported win rates describe the benchmark's scenarios and policies.
For close decisions, repeat with fresh validation seeds or a larger independent
reference search before changing balance values. Use `--search-seed` to repeat discovery with a different candidate sample and
battle schedule. Use `--validation-start` to select a fresh validation range.
For example, compare searches with seeds 0 and 1 on the same validation range,
then repeat with another validation range to check stability.

Cache identities include engine, data, policy and search code versions.
Use `--no-cache` for cold-run timing. Detailed combat traces remain available
separately for investigating mechanics.

## Calibration

For a small calibration, run Dylan, Aurora, Zero and Soul with two or more
search seeds. Compare their selected builds and win rates on a shared, disjoint
validation range. Repeat with another validation range. Compare runtime with a
cold run on the same machine. A larger reference search is still needed to
estimate how much strength the bounded search misses.

Run the comparison against the retained independent-search reference with

```sh
python3 calibrate_joint.py --workers 4 --output Reports/joint-calibration.json
```

This compares two joint discovery seeds and the previous independent selection
for Dylan, Aurora, Zero and Soul on the same fresh validation schedule with
unequipped allies. It measures the selected configurations under that common
condition. It does not establish a global optimum.
