# Reborn event schema

Schema version 4 records vulnerability in tenths of a percentage point using `vulnerability_tenths_percent`. Exposed linked status values use the same units. Version 3 removes the damage distribution field and its tags. Target shape remains available.

## Interfaces

- `detailed_trace` returns a result and structured events for one seeded battle.
- `mechanic_definition` looks up registered mechanics, permitted event types,
  tags, duration policy and available ability metadata.
- `validate_trace` checks the catalog, event ordering, causal references,
  status instance origins, exact ratios, and damage metadata.
- `summarize_trace` derives outcome, turns, damage, healing and knockouts
  from validated events.

Normal rating runs derive outcome and turn count from the same typed
`battle.finished` event used by the detailed trace. The normal path reduces
that terminal event immediately and does not retain a full event history.
Ratings use win rate only. Damage and healing totals require a detailed trace.

## Lifecycle coverage

Luna's marks and separate Vulnerability stacks, Dylan's Lethality and critical
stacks, Shred, enemy Vulnerability, speed effects, Stun, Bleed, Radiant Glow
and shield changes have explicit lifecycle recording. Source-derived damage
records its source amount, percentage in quarter units and pool. Progress
changes include exact before and after ratios.

Other kit and rune statuses record changes at their mutation sites, including
grants, refreshes, consumption and turn ticks. The trace keeps source attribution
for each tracked instance. Aggregated buffs and shields still reflect the
engine's combined pools where the game does not maintain separate instances.

## Checks

```sh
cargo test --release --offline --manifest-path reborn/Cargo.toml
cargo clippy --offline --manifest-path reborn/Cargo.toml --all-targets -- -D warnings
cargo run --release --offline --manifest-path reborn/Cargo.toml --example detailed_trace -- 42
cargo run --release --offline --manifest-path reborn/Cargo.toml --example profile_trace -- 1000 5
```

The catalog test covers 720 battles spanning the roster, rune sets and enemy
types. It compares traced and normal outcomes and validates event records.
Validation also rejects lifecycle transitions without an earlier application.
The trace catalog exercises representative combinations. New mechanics still
require their own lifecycle and attribution tests.

## Performance

The 1,000-seed cold rating run after the lifecycle changes took 45.429 seconds
with eight workers. All report fields except elapsed time matched the validated
reference. The previous schema run took 42.673 seconds. These were separate
runs and host load can affect the comparison.
