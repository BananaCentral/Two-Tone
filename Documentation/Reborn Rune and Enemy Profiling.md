# Reborn Rune and Enemy Profiling

## Implementation

The Rust engine supports the six Phase 1 enemy kits through `Prepared::against_enemies`. Enemy actions use tier weights, target selection, passives and their special effects. Enemy formations may repeat a kit.

`Prepared::with_runes` equips up to four runes per unit, validates distinct stats, applies stat bonuses and activates two- and four-piece sets. All eight active Phase 1 sets have combat hooks. Cooldowns use wearer turns, including stunned turns. Dark Matter immunity is shared per target.

The existing character-only fixtures remain available. The rules version is 5.

## Profiles

Each sample used 600,000 battles on one worker. Percentages represent exclusive attribution to the first executable stack frame. They include shared combat work.

| Enemy formation | Stacks | `Battle::run` | `resolve_targets` | `take_next` |
|---|---:|---:|---:|---:|
| Grunt | 1,386 | 21.5% | 17.0% | 11.0% |
| Elite | 696 | 22.0% | 17.0% | 9.1% |
| Boss | 506 | 22.7% | 16.0% | 10.5% |

The enemy profiles use the extended character roster. Grunt, elite and boss fixtures use four grunts, two elites and two grunts, and one boss, one elite and two grunts respectively.

The following historical rune profiles include a retired set. The rune profiles use Soul, Dawn, Dylan and Luna against the boss formation. All four allies equip the same full set with identical HP, Attack and Speed allocations.

| Set | Stacks | `resolve_targets` |
|---|---:|---:|
| Amplify | 591 | 20.8% |
| Recycle | 371 | 19.4% |
| Aftermath | 583 | 17.7% |
| Unity | 742 | 16.0% |
| Dark Matter | 616 | 16.4% |
| Eternal Sun | 543 | 18.6% |
| Thorns | 523 | 20.5% |
| Sharpness | 498 | 20.1% |
| Armored Assault | 987 | 20.4% |

All profiles reported zero timing errors. Sampling is approximate, especially for short fights. Inlining obscures individual mechanic costs. The figures do not establish rune rankings or full rating throughput. Mixed sets and different stat allocations warrant separate workload measurements.

## Reproduce

```sh
bash reborn/profiling/profile.sh 600000 --enemies --runes
cargo run --release --offline --manifest-path reborn/Cargo.toml --bin reborn-bench -- --characters --enemies boss --rune unity --battles 200000 --workers 4
```

The sampler requires Linux, glibc, GCC and binutils. Its signal-handler backtrace is best effort. Use uninstrumented runs for throughput.

## Verification and remaining work

Tests cover equipment validation, strength scaling, cooldowns, resource changes, damage, immunity, enemy statuses, and serial, parallel and trace consistency. Full independent legacy parity, detailed causal event records, mixed-loadout benchmarking and the rating pipeline remain unverified or incomplete.

Damage resolution remains a common optimization target. Any change should preserve rounding, RNG draw order and trace results.
