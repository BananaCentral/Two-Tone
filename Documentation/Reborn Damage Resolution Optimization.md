# Reborn Damage Resolution Optimization

**Baseline:** `b4f2742`

## Changes

- Calculate critical chance once per attack batch. Recalculate after reflection kills the attacker, since a dead Shade no longer contributes its bonus.
- Skip defense calculation for True Damage.
- Return base defenses immediately when no Shred or personal Lily penetration can affect them.

The per-target critical rolls and damage rounding remain in their original order.

## Measurements

Five alternating release trials per version, 200,000 battles each. Values are median elapsed seconds. Compilation and preparation are excluded.

| Fixture | Workers | Baseline | Updated | Time reduction |
|---|---:|---:|---:|---:|
| Extended roster | 1 | 3.0289 | 2.8329 | 6.47% |
| Extended roster | 4 | 0.9399 | 0.9100 | 3.18% |
| Four-character mirror | 1 | 0.5640 | 0.4731 | 16.12% |
| Four-character mirror | 4 | 0.1774 | 0.1594 | 10.15% |
| Boss formation | 1 | 0.6330 | 0.6109 | 3.49% |
| Boss formation | 4 | 0.2197 | 0.2160 | 1.68% |
| Thorns and boss | 1 | 0.7187 | 0.6880 | 4.27% |
| Thorns and boss | 4 | 0.2263 | 0.2169 | 4.15% |

All trials matched wins, limits, errors and turns. Host load affects timings, especially for short four-worker runs. These measurements cover combat fixtures and do not establish full rating throughput.

## Verification

Separate baseline and updated builds produced identical outcome and turn hashes over 270,000 battles and identical event trace hashes over 4,320 battles. The comparison covered three teams, two enemy formations and nine rune configurations.

Debug and release tests and Clippy passed. A regression test covers reflection killing Shade between targets.

## Reproduce fixtures

```sh
cargo run --release --offline --manifest-path reborn/Cargo.toml --bin reborn-bench -- --roster --battles 200000 --workers 4
cargo run --release --offline --manifest-path reborn/Cargo.toml --bin reborn-bench -- --characters --enemies boss --rune thorns --battles 200000 --workers 4
```
