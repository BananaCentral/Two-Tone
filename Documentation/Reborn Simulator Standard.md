# Two-Tone Reborn Simulator Standard

**Status:** Proposed v0.2  
**Scope:** Lightweight execution of the existing Two-Tone rules

## Purpose

Reborn is a lightweight Rust simulator for running large numbers of turn-based battles and rating characters. Existing mechanic standards and character sheets define the rules. This standard describes how to execute and verify them efficiently.

## 1. Keep the battle loop small

- Store unit IDs, current HP, resources, turn progress and active effects in compact typed structures. Use indexed storage for the small teams.
- Prepare base stats, equipment, enemy formations and immutable ability data once per configuration. Reset only mutable battle state for each seed.
- Advance directly to the next relevant turn or effect boundary. Avoid polling in small time increments. Preserve exact turn timing and duration rules.
- Resolve only applicable effects and triggers. Keep reusable mechanic functions for damage, shields, resources and reactions.
- Avoid formatting text, serializing state and allocating full event histories during ordinary ratings. Enable detailed traces for individual battles using the same resolution functions.

## 2. Run independent battles efficiently

- Give each worker its own reusable battle storage and random state. Share immutable prepared data.
- Assign seeds deterministically and distribute batches across workers. Results must agree per seed across worker counts.
- Deduplicate identical battle configurations within a run. If results are cached across runs, include all relevant inputs and the rules and engine versions in the cache identity.
- Keep result caching optional. Cold measurements execute the requested battles without cached results.

## 3. Preserve accuracy and consistency

- Implement the existing Value, Turn and Cycle, targeting, resource and mechanic standards. Use their rounding and timing rules.
- Test individual mechanics with known values and interactions with small controlled battles.
- Check that tracing and outcome-only execution produce the same result for the same seed.
- Keep failing seeds and configurations reproducible. Use legacy behavior as a comparison where it agrees with the written rules.

## 4. Preserve rating fairness

- Use the documented team selection, encounter weights, action policies and seed schedule consistently.
- Compare builds in matched contexts. Keep selection and scoring seeds separate.
- Report observed team win rate, battle counts and coverage. Record incomplete battles explicitly.
- Run the same full evaluation after optimization to check that outcomes and coverage remain consistent. Any faster development sample must be labeled separately.

## 5. Measure the whole run

Track cold elapsed time, battles per second, memory use and scaling across worker counts. Measure preparation, simulation and reporting separately. Use equivalent workloads and hardware for comparisons.

Optimize the largest measured costs first. Verify mechanics and per-seed outcomes after changes. Track performance as the roster grows.

## 6. Implementation choices to validate

- Benchmark indexed storage and reusable worker memory on representative battles.
- Select a reproducible random generator and record its version.
- Confirm event ordering and tie handling against existing standards. Record any gaps only where the written rules leave them open.
- Establish a full cold benchmark workload and measure the legacy baseline on the same machine.

These implementation choices are proposals pending measurement. Changes to game rules remain separately documented.
