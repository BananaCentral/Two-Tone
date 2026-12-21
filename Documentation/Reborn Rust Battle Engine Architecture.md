# Two-Tone Reborn Rust Battle Engine Architecture

**Status:** Proposed v0.1  
**Scope:** Combat execution and its boundary with simulation and ratings

## 1. Objective

Run complete Two-Tone battles cheaply and reproducibly using the existing mechanic standards. The same combat logic serves interactive play, detailed debugging and automated ratings. Measure throughput and correctness as mechanics are added.

## 2. Components

| Component | Responsibility |
|---|---|
| Content preparation | Validate character, enemy and Rune definitions. Derive equipped stats and prepare immutable battle inputs. |
| Combat engine | Own mutable state, advance turns, resolve actions and effects, determine the outcome. |
| Battle runner | Initialize and reset state for each seed, run a battle to completion or a defined limit, return a compact result. |
| Evaluation | Select teams and builds, schedule simulations, reuse valid results, aggregate win rates and produce reports. |
| Game interface | Ask for legal actions and submit a choice to the combat engine. |

The combat engine has no database, file I/O or report formatting. The runner can use it directly without going through the game interface.

## 3. State and inputs

Use typed unit IDs and indexed storage for the small battlefield. Start with straightforward Rust structures and measure their costs before introducing more complex layouts.

- Prepared battle data holds derived stats, ability definitions, equipped Rune effects and encounter configuration. Share it read-only across battles.
- Mutable battle state holds current HP, energy, shared SP, action progress, active statuses, charges and other changing mechanic state.
- Each worker owns its mutable state and random stream. Reset all battle-local fields for each seed.
- Keep variable-length effects where mechanics require them. Bound storage only when the rules provide a real bound.

## 4. Turn progression

Use the existing Turn and Cycle Standard. Initialize the fixed Cycle Value from starting ally Speed and retain action progress through Speed changes, advances and delays.

1. Find the next relevant readiness or scheduled effect boundary.
2. Advance the timeline and update progress using exact arithmetic consistent with the standard.
3. Resolve the ready turn, including stun, legal actions and eligible ultimates under the documented rules.
4. Resolve resulting effects and check the battle outcome.
5. Continue until a valid outcome or the configured limit is reached.

Avoid small time-step polling. For a small team, benchmark a scan of unit readiness against more elaborate scheduling before choosing a data structure. Preserve cycle boundaries and define any unresolved tie order explicitly.

## 5. Effect resolution

Use shared functions for damage, healing, shields, resources, status application and expiration. Character handlers invoke these functions and hold only their specific behavior.

A proposed implementation uses a small queue of typed pending effects with source and target IDs. Resolve them in the order required by the existing rules. This lets follow-ups and reactions schedule further work without holding mutable references into the battlefield. Preserve causal IDs when tracing is enabled.

Check only relevant triggers for each action or effect. Include a diagnostic guard for runaway reaction chains and surface a failure if it fires. Test simultaneous and nested effects against written examples.

## 6. Randomness and output

Choose and version a deterministic random generator and seed derivation scheme. A battle owns its random state. Worker scheduling must not affect the sequence used by that battle.

The runner accepts prepared teams, an encounter, an action policy, a seed and execution limits. It returns the outcome and minimal diagnostic information such as turns or limit termination. Detailed traces are optional and use the same combat resolution path.

Track wins, losses, draws and failures explicitly. Define how each contributes to ratings before publishing results.

## 7. Parallel and incremental runs

Share prepared inputs across workers. Reuse worker-local memory and schedule independent battles in batches. Measure worker counts and batch sizes on the target hardware.

The evaluation layer fingerprints complete battle inputs and relevant rules, engine, policy and RNG versions. After a balance edit, rebuild affected selections and simulate missing or invalidated configurations. Reuse matching results only when dependencies are known to be unchanged. Shared rule or engine changes may invalidate the entire workload.

Report newly simulated and reused battle counts. Compare incremental results with cold results on representative edits.

## 8. Verification and measurement

- Test mechanic values, rounding, turn order, expiration and reaction interactions.
- Compare repeated seeds, serial versus parallel runs, and trace versus outcome-only runs.
- Test state reset by running different battles through the same worker storage.
- Compare representative cases with the legacy simulator and written rules.
- Measure preparation, battle execution, selection and reporting separately. Track cold and incremental elapsed time, battles per second and peak memory.

## 9. Decisions to validate in the prototype

- Exact state layout and effect queue implementation.
- Random generator and seed derivation.
- Scheduling strategy and worker batch size.
- Battle limits and reporting of unresolved outcomes.
- Any tie or reaction ordering that the existing standards leave open.

Begin with a small representative combat slice and benchmark it before porting the roster. Expand coverage as mechanics pass tests and measurements establish a baseline.
