# Reborn event schema

## Interfaces

- `detailed_trace` returns a result and structured events for one seeded battle.
- `mechanic_definition` looks up registered mechanics, permitted event types,
  tags, duration policy and available ability metadata.
- `validate_trace` checks the catalog, event ordering, causal references,
  status instance origins, exact ratios, and damage metadata.
- `summarize_trace` derives outcome, turns, damage, healing and knockouts
  from validated events.

Normal rating runs continue to use the simulation result and do not retain
events. The detailed trace includes a `battle.finished` event for summaries.

## Lifecycle coverage

Luna's marks and separate Vulnerability stacks, Dylan's mark and critical
stacks, Shred, enemy Vulnerability, speed effects, Stun, Bleed, Radiant Glow
and shield changes have explicit lifecycle recording. Source-derived damage
records its source amount, percentage in quarter units and pool. Progress
changes include exact before and after ratios.

Other kit and rune statuses use a snapshot projection with explicit grant
hooks for several refreshes. These can still miss intermediate changes or
misattribute consumption when multiple effects change between snapshots.
Shield tracking represents the engine's combined shield pool.

## Checks

```sh
cargo test --release --offline --manifest-path reborn/Cargo.toml
cargo clippy --offline --manifest-path reborn/Cargo.toml --all-targets -- -D warnings
cargo run --release --offline --manifest-path reborn/Cargo.toml --example detailed_trace -- 42
cargo run --release --offline --manifest-path reborn/Cargo.toml --example profile_trace -- 1000 5
```

The catalog test covers 810 battles spanning the roster, rune sets and enemy
types. It compares traced and normal outcomes and validates event records.
The Event and Tag Standard still requires a complete audit of remaining
snapshot-based effects and event-derived production ratings before claiming
full compliance.

## Performance

The final optimized normal 1,000-seed cold rating run took 42.673 seconds
with eight workers. All character, rune and candidate results matched the
previous report. A separate alternating serial comparison over 30,000 battles
per round, seven rounds, measured medians of 0.299 seconds for the previous
build and 0.307 seconds for the new build. Host variation affects these timings.
The earlier unoptimized implementation was slower and was revised to keep
trace work out of the normal status-ticking paths.
