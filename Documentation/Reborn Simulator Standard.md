# Two-Tone Reborn Simulator Standard

**Status:** Proposed v0.1  
**Scope:** Turn-based combat, simulation and performance rating

## Purpose

Keep combat accurate, repeatable, fair and efficient as the roster expands. The playable game and automated battles should use the same combat rules. This proposal defines how to verify those qualities throughout development.

## 1. Accuracy

- Treat the documented mechanics as the source of intended behavior. Record unresolved rules before implementing them.
- Implement shared rules for damage, defenses, healing, shields, resources, statuses, targeting and turn timing.
- Follow the Value Standard for rounding, stacking and exact turn ratios. Test boundary values and the order of operations.
- Give each mechanic focused tests and add interaction tests for reactions, follow-ups, expiration and simultaneous effects.
- Keep a trace mode with causal links and resolved values following the Event and Tag Standard. Check expected outcomes against hand-calculated examples and legacy behavior where appropriate.
- Review legacy disagreements against the written rules. Record deliberate corrections.

## 2. Consistency

- Give every battle an explicit seed and a specified random generator. Record the engine and rules versions with results.
- Resolve turns on the action timeline using the fixed starting Cycle Value and retained action progress. Follow the Turn and Cycle Standard for speed changes, advances and delays.
- Specify a stable tie-break rule and a resolution order for simultaneous triggers before relying on them in ratings. The existing Turn and Cycle Standard leaves ties open.
- Keep simulation state local to each battle. Identical inputs and seeds must produce identical outcomes regardless of worker count or scheduling.
- Use the same combat resolution in trace and outcome-only modes. Test that tracing leaves outcomes unchanged.
- Retain reproducible seeds and configurations for failures.

## 3. Fairness

- Apply the same rules to all units, with explicit exceptions defined by their kits.
- Use fixed, documented encounter weights, team selection rules and action policies. Track coverage and disclose unavoidable differences in appearances.
- Compare builds in matched contexts with the same seed schedule where practical. Random decisions can diverge after actions differ.
- Separate build selection from final scoring seeds to limit selection bias. Report sample sizes and uncertainty alongside win rates.
- Use team win rate as the rating metric. Record the team, build and encounter context so a rating can be interpreted correctly.
- Detect unfinished battles and report them separately. Define a consistent battle limit and treatment before publishing ratings.

## 4. Efficiency

- Prepare immutable stats, loadouts and encounter data before repeated battles. Keep mutable state compact and reuse worker-local storage where safe.
- Run independent battles in parallel using deterministic seed assignment and bounded batches.
- Avoid allocating detailed traces during ordinary ratings. Keep trace mode available for investigation.
- Deduplicate identical configurations and cache results only when all relevant inputs and rules versions match. Measure cold runs with result caching disabled.
- Profile total runtime across build selection, battle execution, aggregation and reporting. Optimize measured bottlenecks while retaining mechanics.
- Keep full benchmark coverage available. Label any smaller development or adaptive evaluation clearly and validate its rankings against the full benchmark.

## 5. Verification

| Check | Evidence |
|---|---|
| Mechanic correctness | Hand-calculated cases and interaction tests |
| Reproducibility | Repeated seeds produce the same state and outcome |
| Parallel consistency | Serial and parallel runs agree per seed |
| Trace consistency | Traced and outcome-only battles agree |
| Rating fairness | Coverage, seed split and uncertainty are reported |
| Performance | Cold elapsed time, battles per second, peak memory and worker scaling |

Run correctness checks with each mechanic change. Measure representative workloads as the engine grows and run the full cold benchmark at major milestones on comparable hardware. Record the workload, build mode, worker count and cache settings.

## 6. Open decisions

- Exact tie-breaking and simultaneous reaction order.
- Battle limits, draw handling and incomplete-battle reporting.
- Random generator and seed derivation scheme.
- Benchmark workload, performance targets and sampling policy for Reborn.

Resolve these decisions before treating benchmark ratings as final. Record changes to mechanics and benchmark methodology with their versions.
