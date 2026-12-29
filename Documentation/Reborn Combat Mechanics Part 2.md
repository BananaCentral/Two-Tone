# Reborn Combat Mechanics Part 2

**Status:** First real-kit slice implemented and measured

The subsequent [Phase 1 Combat Mechanics](Reborn%20Phase%201%20Combat%20Mechanics.md) document covers the remaining kits and timing fallback.

## Scope

The Rust engine now supports Soul, Dawn, Dylan and Luna through `Character::spec()` and `Prepared::with_characters()`. The existing generic ability path remains available. Named kits may appear once per side. Base stats and tuning use the current balance parameters and character sheets where applicable.

The slice includes Soul's Enhance, charged follow-ups and refill, Dawn's SP passive, Sponsor and Investment, Dylan's Lethality, critical chance scaling and advance, and Luna's Ricochet, independently timed Exposed stacks and Meteor Shower launches. Attack batches retain actual HP loss and target identity for reactions. Marks tick at target turn start. Dylan's Lethality permanently increases Critical Chance and Critical Damage stats by 50%.

## Policy and boundaries

The development policy prioritizes available skills. Soul spends all available SP on Enhance before the ensuing Basic. Dawn selects another living ally at random. Dylan selects a random living enemy. These choices provide a reproducible mechanics workload and are subject to review before rating use.

The mirror benchmark uses named characters on both sides, with 40% starting energy on each side. Exact ties still favor formation index. The mirrored teams use reversed order and are sensitive to this tie rule and the action policy. Its win counts are diagnostic and cannot be used as character balance ratings.

The compact trace records mechanic names and resolved values for selected effects. Full causal event IDs, the full Event and Tag Standard, remaining six character kits, enemy roster, Rune mechanics, independent legacy parity and the full rating pipeline remain to be implemented or validated. Per-source marks for duplicate copies of a named character are unsupported and rejected at preparation.

## Verification

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo test --release --manifest-path reborn/Cargo.toml --offline
cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --characters --battles 1000000 --workers 4
```

Tests cover resources, Sponsor and Enhance separation, Exposed expiration, Dylan's Lethality and relative critical chance, Soul's targeting and Luna's reaction, Meteor charges, and trace/worker agreement for 500 seeds.

## Release measurements

One million uncached battles per trial, seeds 0–999,999. Preparation and compilation are excluded. Three trials per worker count on the current development host.

| Workers | Seconds | Median |
|---|---|---:|
| 1 | 1.6755, 1.7862, 1.7488 | 1.7488 |
| 4 | 0.5555, 0.5945, 0.5625 | 0.5625 |

Both worker counts produced 913,171 ally wins, 7,765,764 turns, zero limits and zero timing errors or stalls. Four workers were about 3.11 times as fast by median. Host load can affect timings. This short mirror is not an equivalent legacy full-rating workload.

## Sampling profile

A Linux SIGPROF backtrace sampler requested a 2 ms interval during three million mirror battles on one worker. A release build included debug symbols and frame pointers. Of 1,365 stacks with an executable frame, the first executable frame was attributed as follows.

| Function | Samples |
|---|---:|
| Battle::run | 38.8% |
| Battle::resolve_targets | 26.4% |
| ricochet_reaction | 9.2% |
| Battle::new | 7.2% |
| character_attack | 5.4% |
| Battle::strike_hits | 4.3% |
| Other | 8.7% |

Inlining and sampling overhead limit attribution precision. The next profiling target is damage resolution and reaction dispatch on a broader roster with longer fights. The timing arithmetic was a small share of this workload.
