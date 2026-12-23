# Hierarchical Performance Testing Standard

## Status and scope

This document specifies the approved testing standard and implemented hierarchy. Rust remains the combat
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
| 2 | Rune performance | Read ideal Rune sets, stat allocations and teammate results for validation contexts. Compare full and mixed builds on matched users and encounters. Publish Rune and build rankings. |
| 3 | Ideal teammates | Test every legal three-teammate combination for each character. Publish the top five teams and their measured results. |
| 3 | Ideal Rune sets | Test every legal four-piece and two-plus-two build for each character. Publish ranked builds, including mixed sets. |
| 3 | Ideal Rune stat allocation | Battle-test complete legal stat allocations without Rune set effects. Rank the top five by measured results. |

Each test can run independently with explicit inputs. Higher-priority tests
resolve missing or invalid dependencies and reuse valid results when available.
Priority describes report orchestration, not the order in which battles run.

## Independent discovery

Each discovery test starts with **20 battles** per candidate and team context.
The schedule uses seven basic-focused, seven skill-focused and six balanced
battles. Candidates tied at a score affecting the shortlist receive
**5 additional battles**. The combined schedule has eight or nine battles per policy.
Record wins and completed battles and rank by observed win rate. Use the same
seed schedule, enemy formations and action profiles for competing candidates.
Rank all candidates by their final win fraction, including the additional
battles when applicable. Remaining ties use a deterministic ordering.
Report initial and tie-break counts separately. Small samples can leave ties.
The extra five battles go to every candidate in a tied group that intersects
the shortlist, including candidates beyond the cutoff. Untied candidates retain
their 20-battle results. Treat close rankings as provisional.

### Generic reference benchmark

Discovery rotates through three generic enemy stat scales. Generic units use the shared
600-point baseline with 80 HP, 20 Attack, 5 Physical Defense, 5 Magical Defense,
20 Speed and 10% Critical Chance. Their mixed-damage actions use a 1.0 single
basic, 1.25 blast skill and 1.5 AoE ultimate costing 100 energy. They have no
passives or Runes. Both sides use the selected action policy and normal
resources. Stat and Rune discovery place the tested character in the first
allied slot. Teammate discovery balances formation slots as described below.

| Scale | Enemies in all three discovery tests |
| --- | --- |
| 1× | Five generic enemies |
| 1.25× | Four generic enemies |
| 1.5× | Three generic enemies |

The resulting enemy stats are shown below.

| Stat | 1× | 1.25× | 1.5× |
| --- | ---: | ---: | ---: |
| HP | 80 | 100 | 120 |
| Attack | 20 | 25 | 30 |
| Critical Chance | 10% | 12.5% | 15% |
| Physical Defense | 5 | 6 | 8 |
| Magical Defense | 5 | 6 | 8 |
| Speed | 20 | 25 | 30 |

Scale every base stat, including Speed and Critical Chance. Round whole-number
stats to the nearest integer, with halves rounded up. Critical Chance uses
quarter-percent units. Ability multipliers, costs and policies remain
unchanged. The first nine battles cover every scale and action-policy
pairing. Twenty battles give each scale and policy six or seven appearances.
At 25 battles each appears eight or nine times.

For each character, run a reference team of that character and three generic
allies against the same scaled enemy formations used in teammate discovery.
Report its wins alongside each
teammate candidate's improvement over the matched reference. A 20-battle
candidate uses the 20-battle reference, and a tied 25-battle candidate uses the
25-battle reference. This measures improvement over generic allies.
The reference is reported alongside the team win rate. It does not change
the ranking of candidates tested against the same schedule.

### Ideal teammates

For each character, enumerate all distinct teams containing that character.
With ten characters, four-member teams give 84 combinations per character
and 210 unique unordered teams overall. All named teammates use their base
stats and abilities without Runes. Share results only when the ordered
combat configuration and all battle conditions match.

Do not require a synergy connection. Record the team win rate as contextual
evidence for each member. A team result alone does not isolate an individual
character's contribution.

Evaluate each unordered team using a deterministic sequence of formation orders
derived from its alphabetically sorted members. Rotate each circular order
through all four slots, then advance to the next circular order. The first
20 seeds place each member in each slot five times. The five tie-break seeds
continue the sequence. This preserves Blast adjacency and turn-order mechanics
while balancing slot exposure. All members receive the same team result, which
can be reused across their discovery lists. Rotate the subject and three
generic allies in the reference benchmark as well.

### Ideal Rune sets

Enumerate all legal four-piece sets and two-piece plus two-piece combinations.
Eight sets give eight full and 28 mixed candidates before legality checks.
Use the subject and three generic baseline allies with the fixed reference stat
layout for comparisons. Keep the allies unequipped. Record the reference
context so the list can be reproduced. Keep full and
mixed results available separately as well as in a combined ranking.

### Ideal Rune stat allocation

Stat discovery is per character and independent of Rune set effects.
Complete allocations are tested with the subject and three unequipped generic
baseline allies. The test does not repeat the search for each Rune set.

Enumerate distinct legal totals across HP, Attack, both defenses, Speed and
Critical Chance. Each substat contributes one 20% unit and each main stat
contributes two units. Four Runes provide 20 units in total. Respect distinct
main stats and distinct stats on each piece. Construct one legal layout per
total, so interchangeable layouts do not repeat the same battle.

Equip all bonuses in each allocation simultaneously. Disable Rune set effects
and keep generic allies unequipped. Start with twenty matched battles per allocation.
Give tied candidates affecting the top five five additional battles.
Rank by measured wins and publish the five highest ranked allocations. Remaining ties use
deterministic ordering.

## Reproducible reference contexts

Ideal teammate, Rune set and stat allocation discovery have equal priority.
Each runs independently of the other two. Rune and stat discovery use the
subject in the first slot with three generic baseline allies. The generic allies
remain unequipped. For Rune discovery, hold the rotating reference stat layout
fixed across competing sets. All three discovery tests use five 1×, four 1.25×,
and three 1.5× generic enemies and the action policies above.
Character and Rune performance validation can still
use the discovered named teams.

The initial discovery lists describe performance under these conditions.
Character performance takes the top five teammates and Rune sets and the
**top three** stat allocations. Test their combinations together on independent
validation seeds, for at most 75 combinations per character.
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
character, teammates, stat allocations, encounters, policies and seeds.
Test all 36 builds across the top five teams and top five stat allocations.
At 90 battles per combination this gives up to 81,000 battles per character.
Publish full and mixed build rankings separately and together, with each
build's pooled win rate. Also publish each character's best build or tied
builds, including full and mixed options. Select them using pooled results
across matched teams and allocations. Keep detailed wearer rates in the
combined results for verification. Report coverage and rank by the unrounded
win fraction.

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
- Encode each allied loadout once per job and reuse it across enemy formations
  and action policies. Cache bounded enemy encodings. Each Rust preparation
  still owns its immutable combat inputs.
- Cache encoded loadouts and unit identities across candidates. Read cached
  scores in bounded batches and distribute worker chunks according to the
  worker count.
- Batch fixed-formation encounter groups and their seeds into one Rust call
  per candidate. Preserve the separate balanced-position path for teammate
  discovery. Both paths use the same seeded combat engine.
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

Character performance tests the top-five team and Rune choices with the top
three stat allocations. Rune performance compares every legal build across
the subject's top-five teams and top-five stat allocations, with fixed best
discovered equipment on allies.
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
