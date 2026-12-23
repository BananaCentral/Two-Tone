# Hierarchical Performance Testing Standard

## Status and scope

This document specifies the implemented hierarchy. Rust remains the combat
engine. Run `python3 reborn/run_rating.py --help` for the command options.

The goal is to select configurations using observed win rates, reuse valid
results and make the conditions behind every recommendation inspectable.
Tags describe capabilities and legality. They do not rank candidates or
exclude legal candidates from discovery.

## Test hierarchy

| Priority | Test | Inputs and outputs |
| --- | --- | --- |
| 1 | Complete performance | Resolve both priority 2 tests and their dependencies. Publish one consolidated report and a reuse summary. |
| 2 | Character performance | Read the three priority 3 result lists. Test the selected configurations and rank every character by independently measured team win rate. |
| 2 | Rune performance | Read ideal Rune sets and character stat results, plus teammate results for context. Compare full and mixed builds on matched users and encounters. Publish Rune and build rankings. |
| 3 | Ideal teammates | Test every legal three-teammate combination for each character. Publish ranked teams and their measured results. |
| 3 | Ideal Rune sets | Test every legal four-piece and two-plus-two build for each character. Publish ranked builds, including mixed sets. |
| 3 | Ideal Rune stat allocation | Measure each stat at each allocation amount independently. Recommend legal allocations independent of Rune sets. |

Each test can run independently with explicit inputs. Higher-priority tests
resolve missing or invalid dependencies and reuse valid results when available.
Priority describes report orchestration, not the order in which battles run.

## Independent discovery

Each priority 3 test starts with **5 battles** per candidate. Candidates tied
at a score affecting the top-five shortlist receive **5 additional battles**.
All tied amounts for the same stat receive the additional battles.
Record wins and completed battles and rank by observed win rate. Use the same
seed schedule, enemy formations and action profiles for competing candidates.
Preserve the initial score order between groups, then rank each tied group by
its combined ten-battle score. Remaining ties use a deterministic ordering.
Report initial and tie-break counts separately. Five and ten battles provide
coarse rankings, so close candidates can remain tied.

### Ideal teammates

For each character, enumerate all distinct teams containing that character.
With ten characters, four-member teams give 84 combinations per character
and 210 unique teams overall. Use a documented, fixed reference equipment
configuration for discovery. Share results for a team across its members
only when the effective equipment and all battle conditions match.

Do not require a synergy connection. Record the team win rate as contextual
evidence for each member. A team result alone does not isolate an individual
character's contribution.

### Ideal Rune sets

Enumerate all legal four-piece sets and two-piece plus two-piece combinations.
Eight sets give eight full and 28 mixed candidates before legality checks.
Use fixed, declared teammates and character stat allocations for comparisons.
Record the actual contexts used so the list can be reproduced. Keep full and
mixed results available separately as well as in a combined ranking.

### Ideal Rune stat allocation

Stat discovery is per character only. It does not account for Rune set
effects or Rune set identity. It does not optimize for different teammates.
Normal abilities can still occur in the fixed reference team. The test does
not repeat the stat search for each full or mixed set.

Measure HP, Attack, Physical Defense, Magical Defense, Speed and Critical
Chance separately at 0 through 5 units. One unit is a 20% substat bonus
using the shared stat baseline. A main stat contributes two units. Zero is
the same unequipped reference for all six stats and is simulated once.
This gives 31 distinct initial configurations and 155 initial battles per
character. Tied stat amounts receive five additional battles.

Only the stat being measured receives a bonus. Keep reference teammates
unequipped and use the same reference team and schedule for every amount.
Publish the measured win counts and rates for every stat and amount.

Use a budget of 20 units to construct the five highest-scoring legal
allocations. The score sums each stat's isolated win-rate improvement over
zero, normalized to a ten-battle scale. A small dynamic program selects amounts without simulating combined
allocations. Ties favor more balanced amounts, then a deterministic stat
order. Construct one legal four-piece layout for each recommendation with
distinct mains and distinct stats per piece. The score is an estimate of
combined performance, and does not measure interactions between stats.
Character performance validates the recommended layouts in actual combat.

## Reproducible reference contexts

Discovery must have a defined starting context without circular dependencies.
Reference teams use the subject and the next three characters in the sorted
roster, wrapping at the end. Reference teammates have no equipment. For the
stat test, disable all Rune set bonuses and apply only the probed stat.
For the teammate test, use unequipped teams. For the Rune test, hold
teammates and the rotating reference stat layout fixed across competing sets.

The initial discovery lists describe performance under these conditions.
Character performance takes the **top five** entries from each of the
teammate, Rune set and stat allocation lists. Test their combinations together
on independent validation seeds, for at most 125 combinations per character.
Use all available entries when a list contains fewer than five. Record ties
with a deterministic tie-breaker and publish the tested alternatives.
The winning combination is the best among the combinations actually tested.

## Performance evaluation

Character performance loads the teammate, Rune set and stat allocation lists
for each character. It assembles the selected configurations, runs the
validation battles and ranks characters by observed team win rate. It does
not rerun the stat search per set. Publish the selected team, set, allocation,
win counts, battle counts and alternative configurations with each result.

Rune performance compares each build against alternatives using the same
character, teammates, stat allocation, encounters, policies and seeds.
Publish per-user results and full versus mixed results. Aggregate only over
declared matched contexts and report coverage. Keep standalone Rune effects
and two-plus-two build outcomes distinguishable in the report.

Discovery and validation seed ranges are disjoint. Validation defaults to 90
battles per configuration. Each schedule uses a deterministic ordering of the
encounter and action-profile pairs. Discovery and tie-break battles cover only a subset
of those pairs, so rankings can change with more validation battles. Report timeouts,
incomplete battles and failures explicitly; do not silently count them as
losses or publish a complete ranking from incomplete data. Show sample sizes
and uncertainty alongside close rankings.

## Versions and reuse

Give each run a human-readable label and a machine-readable manifest with
content hashes. Include the following dependencies.

| Component | Versioned inputs |
| --- | --- |
| Characters | Kit definitions, targeting, costs, durations and passive behavior |
| Base stats | Character stat values, conversion baselines and rounding |
| Runes | Set effects, thresholds, cooldowns and equipment rules |
| Mechanics | Combat engine rules, timing, damage, status and resource behavior |
| Encounters | Enemy kits, stats, formations and encounter weights |
| Test method | Reference contexts, action policies, seeds, batch sizes, repetitions and ranking rules |
| Dependencies | Exact result-list versions consumed by a higher-priority test |

Enable persistent local result reuse by default, with an explicit uncached
option for verification. Keep discovery results and battle counts in the store.
Key battle results by effective combat configuration,
relevant rule versions, encounter, policy and seed. Store list manifests
separately from battle results. A list is reusable only when its input
manifest and search definition match.

Changing a Rune effect invalidates affected Rune and combat results, while
the independent stat candidate list remains valid if its own inputs have
not changed. Changing a base stat or stat conversion invalidates affected
stat results and downstream selections. Global combat changes invalidate
affected battle results. Recompute downstream rankings when any consumed
list changes. The current implementation conservatively fingerprints the Rust binary and
combat sources along with component versions. A combat source or binary change
therefore invalidates all affected stored results through the shared version.
Use conservative invalidation when dependencies are uncertain.
Keep an explicit uncached mode for verification.

## Efficient execution

- Enumerate legal teammate and Rune candidates and deduplicate equivalent
  effective combat configurations before simulation. Preserve mappings back
  to candidate labels. Stat discovery measures individual amounts.
- Batch seeds in Rust and return win counts. Keep detailed traces available
  for diagnostics without collecting them for every rating battle.
- Share exact battles across tests and reuse immutable prepared inputs.
  Allocate fresh mutable battle state for each seed.
- Stream bounded work batches to workers. Avoid materializing the full
  candidate-by-seed product in memory. Write result counts in batches.
- Record requested, executed, reused, failed and completed battle counts,
  elapsed time and peak memory where available. Keep cold and reused runs
  separate in performance measurements.
- The exhaustive discovery contract covers every legal candidate. Any
  optional exploratory search or early stopping must be labeled separately
  and must not be reported as exhaustive.

## Commands

Build the release library after changing Rust code. Run
`python3 reborn/run_rating.py complete` to resolve all tests. Use
`character`, `rune`, `teammates`, `runes` or `stats` for individual tests.
An optional `--name` limits the reported character. Performance tests resolve
the selected teammates' Rune and stat lists as needed for their equipment.
Use `results --key STAGE_KEY --limit 20 --offset 0` to page through the full
stored rankings. `--no-cache` uses an in-memory store for a fresh run.

Character performance tests the top-five cross product. Rune performance
compares every legal build across the subject's top-five teams, with the
subject's top stat allocation and fixed best discovered equipment on allies.
Aggregate Rune rankings pool matched contexts across wearers. Reports include
stage keys, counts, top candidates, version manifests and reuse metrics.

## Implementation and verification

1. Define manifests, version dependencies, result schemas and exact battle keys.
2. Implement canonical candidate generation and validate enumeration counts.
3. Implement independent stat, teammate and Rune discovery runners.
4. Connect character and Rune performance to versioned result lists.
5. Add the complete test orchestrator and explicit reuse controls.
6. Verify cold versus reused results, invalidation, serial versus parallel
   determinism, matched seeds and selection/validation separation.
7. Profile a representative cold run and measure memory before scaling up.
