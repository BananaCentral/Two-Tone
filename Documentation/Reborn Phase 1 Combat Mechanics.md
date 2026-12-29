# Reborn Phase 1 Combat Mechanics

**Status:** All twelve character handlers are implemented in Rust with targeted mechanic tests. Historical Python parity comparisons remain limited to their original fixtures.

## Current kits

| Character | Mechanics exercised |
|---|---|
| Soul | True-damage Follow Ups, Enhance, charge refill |
| Dawn | Starting and maximum SP, Basic amplification, ally Action Advance |
| Dylan | Lethality critical stat amplification, critical chance scaling, action advance |
| Luna | Ricochet marks, Exposed vulnerability, Meteor Shower charges |
| Logan | HP drain, stacking shields, Siphon and empowered Siphon, Bleed, Taunt |
| Lily | 50% Magical Penetration, 50% Magical Shred, 50% party Magical amplification |
| Tsunade | Momentum, Physical Penetration, Physical Shred, Attack boost |
| Angel | Turn-start healing, rotating Pressure Jet modes, Tidal Wave field |
| Aurora | Cosmic Veil, HP-based True damage, Radiant Glow, DoT transfer, vulnerability field |
| Shade | Shadow Cast, action delay, Eclipse healing, Desolated Prism Speed and energy |
| Zero | Filter, Corrosion, Screening DoT application field |
| Autumn | Dew, Serene Grace healing and Attack, empowered Basic, Rally |

Use `Character::spec()` for base stats and attach identities with `Prepared::with_characters()`. Each named kit can appear once per side. Individual character sheets describe costs, durations, and targeting.

## Shared timing

Complex combinations of speed changes and action adjustments can produce reduced fractions too large for the checked 128-bit scheduler. The fast scheduler remains the default. On a timing error the runner replays the same seed using an arbitrary-precision exact scheduler. Traced battles use the same fallback and discard the incomplete trace. The vendored numeric crates support offline builds.

Seed 24786 previously reached a timing error in the Phase 1 fixture. A regression test now checks the fallback against the wide scheduler directly. Another test compares both schedulers over 50 ordinary seeds.

## Development policy and scope

Rating uses Basic-focused, Skill-focused, and Balanced profiles. Shade's Eclipse costs 1 SP and heals living allies for 10% of Shade's maximum HP, restoring 20 Energy to Shade. Desolated Prism costs 100 Energy and grants the living party 50% Speed for two turns and 20 Energy. Named characters can be mirrored on either side for diagnostics.

Rune effects, enemy kits, trace records, and the hierarchical rating pipeline are implemented. See the testing standard for discovery and validation settings. Historical parity fixtures do not establish parity for every current mechanic.

## Verification

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo test --release --manifest-path reborn/Cargo.toml --offline
cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --roster --battles 100000 --workers 4
```

Tests cover the new effects, 400 seeds across two roster configurations, serial/parallel agreement, and trace agreement. The original four-kit tests cover another 500 seeds.

## Historical cold benchmark

The `--roster` fixture runs Logan, Lily, Tsunade and Angel against Aurora, Shade, Soul and Luna. This is a combat development fixture with named characters on both sides. It is not a full rating run or a balance result.

Three release trials of 100,000 uncached battles, excluding compilation and preparation:

| Workers | Seconds | Median |
|---|---|---:|
| 1 | 1.5067, 1.5363, 1.4982 | 1.5067 |
| 4 | 0.4707, 0.4567, 0.4534 | 0.4567 |

Both worker counts produced 97,922 ally wins, 3,109,316 turns, zero limits and zero errors. Four workers were about 3.30 times as fast by median on this host. The heavily asymmetric fixture cannot establish character balance or a speedup over the legacy full rating pipeline.

A separate Linux SIGPROF sample taken before the wide fallback was added attributed roughly 18.5% of executable frames to damage resolution, 15.7% to ratio addition, 10.1% to timeline selection and 9.2% to clock readiness updates. Inlining and sampling overhead limit precision. Timing-heavy real kits warrant further measurement as enemy and Rune effects are added.

## Speed Efficiency

Reborn uses fixed-duration cycles and independent Speed Efficiency. See the
[Speed Efficiency Standard](Speed%20Efficiency%20Standard.md) for the
formula, signed Speed, rounding, modifiers and trace schema changes. Historical
Python parity fixtures retain their original timing in the test harness.
