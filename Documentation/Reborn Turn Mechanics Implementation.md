# Two-Tone Reborn Turn Mechanics Implementation

**Status:** Prototype implemented  
**References:** [Turn and Cycle Standard](Turn%20and%20Cycle%20Standard.md), [Skills, Ultimates, and Stun Standard](Skills%2C%20Ultimates%2C%20and%20Stun%20Standard.md), [Value Standard](Value%20Standard.md)

## Implemented

- Compute Cycle Value once from average starting ally Speed, rounding to the nearest whole number. Keep it fixed throughout the battle.
- Order fixed-Speed turns by exact cross multiplication. Use a lazy exact-rational timeline when a timing effect first occurs.
- Preserve accumulated progress when Speed changes. Action Advance and Delay add or subtract progress, including negative progress and immediately ready turns.
- Track timed Speed modifiers and expire them on the affected unit's turns.
- Stun skips the affected unit's turn, counts down on that turn and prevents ultimates and follow-ups while active.
- Check eligible ultimates at each turn opportunity. Trace cycle boundaries, turn skips, Speed changes and progress adjustments.

## Representation

The fixed-Speed path compares each unit's next turn time using its turns taken and Speed. The dynamic path stores each unit's last synchronized progress, Speed and next readiness time as reduced integer ratios. Only clocks affected by a turn or timing effect are synchronized. Cycle boundaries occur at multiples of 1 / Cycle Value in this time coordinate. Turns exactly on a boundary belong to the ending cycle.

Ability values for Advance, Delay and Speed use quarter-percent units. A value of 400 means 100%. Arithmetic overflow returns `TimingError`. A battlefield with no possible next turn returns `Stalled`. Evaluation must report these separately from wins and losses.

## Provisional choices

The existing turn standard leaves exact ties open. The prototype breaks ties by formation index, which can favor the first side. Establish the intended rule before using these results for final ratings.

Speed effects currently refresh by source and target, and count down after the target's turns. An effect applied during the target's own turn begins counting on its next turn. Reapplying Stun to an already stunned unit is ignored. These policies require review where the written standards leave stacking or expiration open.

The prototype selects random eligible targets for ally advances and enemy delays, slows and stuns. Real character kits may require different targeting. Ultimate checks run in formation order at turn opportunities. The complete action and event standards still need integration.

## Verification

Run from the repository root

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo test --release --manifest-path reborn/Cargo.toml --offline
cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --battles 10000 --workers 4 --timing
```

Tests cover exact progress after Speed changes, Advance and Delay, zero Speed, cycle boundaries, Stun, expiration, and agreement between traces and parallel runs.

One release-mode development run took 0.907 seconds for 10,000 synthetic battles with timing effects on four workers. It reported two turn limits and zero timing errors or stalls. A separate fixed-Speed fixture took 3.064 seconds for 100,000 battles. The fixtures differ, and timings vary with host load. Neither is a full legacy rating benchmark.

## Remaining work

Validate the timing policies with real character kits, add full causal event records, and compare controlled scenarios against the written rules and legacy behavior. Profile the rational timeline under representative timing-heavy workloads before further optimization.
