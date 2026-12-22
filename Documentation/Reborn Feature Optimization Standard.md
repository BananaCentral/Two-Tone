# Reborn Feature Optimization Standard

## Purpose

Every new mechanic, character, Rune, enemy and simulator feature should preserve
the written combat rules while keeping large rating runs practical. Use this
standard with the [Simulator Standard](Reborn%20Simulator%20Standard.md) and
[Event Schema](Reborn%20Event%20Schema.md).

## 1. Define the behavior

- Specify triggers, targets, scaling, rounding, stacking, duration, cooldown,
  expiry, source ownership and interactions before optimizing.
- Add focused tests for boundaries and interactions, including death, stun,
  repeated triggers, half-strength Runes and timing ties where relevant.
- Separate intentional balance changes from execution-only changes in review.
  Record any unresolved rule interpretation.

## 2. Keep the hot path small

- Resolve immutable specs, equipment, tags and numeric values during preparation.
  Keep per-battle mutable state in typed, indexed storage.
- Reuse shared damage, resource, status and timing handlers. Register new
  triggers and check only eligible living units and active effects.
- Advance to the next relevant boundary. Avoid scanning the entire roster or
  rebuilding collections for each action when the relevant sources are known.
- Reuse worker-local storage and batch seeds. Keep workers independent and
  deterministic for each seed.
- Retain exact rounding, random draw order and timing semantics. Keep the
  checked arithmetic and exact fallback for unusual values.
- Emit detailed events only when tracing is enabled. Record causal sources,
  status lifecycle and actual resolved values at mutation sites.

## 3. Verify correctness

- Run the focused mechanic tests, Rust release tests and reference fixture
  checks. Add regression cases for any discovered failure.
- Check traced versus normal execution and serial versus parallel results for
  identical seeds. Include representative interactions with existing mechanics.
- For execution-only changes, compare per-seed outcomes and turns against the
  baseline. Compare detailed traces where event behavior can change.
- For intended rule changes, document expected differences and check against
  the new rules. Use matched contexts and independent scoring seeds for ratings.
- Keep the written reference and Rust behavior aligned. Regenerate fixtures
  from the reference after reviewing the intended changes.

## 4. Measure cost

- Record the baseline commit, workload, seed range, worker count, build mode,
  machine, elapsed time, executed battles and any failures or limits.
- Start with a representative serial fixture and profile the largest costs.
  Compare alternating release trials on the same machine. Include relevant
  mixed teams, enemy tiers and Rune strengths.
- Measure the full cold rating run after changes that affect combat or rating
  execution. Record peak memory and worker scaling when those are relevant.
  Keep compilation time separate from simulation time.
- Use identical seeds and settings for comparisons. Report noise and coverage
  limits. Retain a performance-only change when outcomes agree and the measured
  benefit justifies the complexity. A new mechanic may add unavoidable work.
- Keep cache-enabled measurements separate from cold measurements. Fingerprint
  all rule, engine, loadout and policy dependencies. Recompute selections when
  their inputs change.

## 5. Run the checks

From the repository root, run the standard release tests and reference checks

```sh
python3 reborn/check_change.py
```

For a full uncached rating run with sampled Linux process-tree memory

```sh
python3 reborn/check_change.py --full --workers 9 --output-dir /tmp/reborn-check
```

For a performance-only comparison against an existing compatible release
library, add `--baseline-library /absolute/path/to/libtwotone_reborn.so`.
The comparison checks outcome hashes on its fixed fixture and alternates trials.
It complements the full workload and trace checks. The memory sampler requires
Linux with `/proc` and may count shared pages more than once.

Use `--help` for options. The default check runs tests and fixture validation.
The full benchmark is explicit so routine edits can use the faster checks.
See [Cold Run Memory and Profiling](Reborn%20Cold%20Run%20Memory%20and%20Profiling.md)
for existing profiling commands.

## Review record

For each change, record the mechanic rules and tests, expected outcome changes,
baseline and candidate measurements, cache implications, and any remaining
limitations. Include the relevant report path when a full run was performed.
