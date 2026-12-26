# Reborn Phase 1 Combat Mechanics

**Status:** All ten character handlers implemented in Rust, with targeted mechanic tests. Full legacy parity remains unverified.

## Added kits

| Character | Shared mechanics exercised |
|---|---|
| Logan | HP drain, stacking shields, Siphon, empowered Siphon, Taunt |
| Lily | Magical Penetration, independent Magical Shred, next-Magical-attack amplification |
| Tsunade | Action Advance, Stun, Physical Shred, timed Attack Boost |
| Angel | Turn-start healing, Slow, rotating skill modes, current-HP drain and healing |
| Aurora | Cosmic Veil, stacking damage over time and transfer on death, timed party Attack Boost |
| Shade | Proc and critical chance scaling, action delay, healing and energy, per-source automatic attacks |

Soul, Dawn, Dylan and Luna remain supported. Use `Character::spec()` for base stats and attach identities with `Prepared::with_characters()`. Each named kit can appear once per side.

## Shared timing

Complex combinations of speed changes and action adjustments can produce reduced fractions too large for the checked 128-bit scheduler. The fast scheduler remains the default. On a timing error the runner replays the same seed using an arbitrary-precision exact scheduler. Traced battles use the same fallback and discard the incomplete trace. The vendored numeric crates support offline builds.

Seed 24786 previously reached a timing error in the Phase 1 fixture. A regression test now checks the fallback against the wide scheduler directly. Another test compares both schedulers over 50 ordinary seeds.

## Development policy and scope

The policy prioritizes available skills. Shade uses Eclipse when another ally needs HP or energy, or while Desolated Prison is active. Eclipse is free in this implementation. Named characters can be mirrored on either side for diagnostics.

The current balance parameters supply costs and values where older sheets differ, including Lily and Aurora. Angel's Monsoon Spring uses the current-HP drain from her sheet. Timing ties still favor formation order. These choices and the skill policy require review before publishing ratings.

The shared mechanics cover the ten character kits. Rune effects, Phase 1 enemy kits, full causal event records, selection and rating pipelines, persistent caching, and controlled legacy parity remain outstanding. Duplicate named kits on one side are rejected.

## Verification

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo test --release --manifest-path reborn/Cargo.toml --offline
cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --roster --battles 100000 --workers 4
```

Tests cover the new effects, 400 seeds across two roster configurations, serial/parallel agreement, and trace agreement. The original four-kit tests cover another 500 seeds.

## Cold benchmark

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

## Dylan

| Stat | Value |
|---|---:|
| HP | 48 |
| Attack | 32 |
| Critical Chance | 14 |
| Physical Defense | 2 |
| Magical Defense | 2 |
| Speed | 32 |

Lethality marks each enemy Dylan attacks for two turns. Attacking an already marked enemy does not refresh the mark. After a hit on a marked enemy, execute it if its remaining HP is at or below 10% of maximum, or 15% if that hit critically strikes.

The basic attack deals 0.5× physical Blast damage, restores 10 energy and grants 1 SP. It increases Dylan's Critical Chance stat by 15% for two turns, stacking up to four times. The increase is relative to the stat, with stacks additive. Existing stacks refresh when Dylan uses the basic attack.

First Strike deals 2.0× physical single-target damage against an unmarked enemy and 1.0× against a marked enemy. Ambush deals 1.25× physical AoE damage and advances Dylan's action by 100%. It costs 100 energy.
