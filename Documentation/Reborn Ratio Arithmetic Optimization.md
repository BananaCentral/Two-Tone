# Reborn Ratio Arithmetic Optimization

## Change

Compare reduced ratios with signed 64-bit components using exact 128-bit cross products. Each product fits in a signed 128-bit integer. Larger components retain the checked wide arithmetic and arbitrary-precision fallback.

An integer-add shortcut was also tested and discarded after isolated trials showed no consistent improvement.

## Measurements

Five alternating release trials per version and worker count, using `reborn-bench --roster --battles 200000`. Baseline includes the preceding timing optimization. Compilation is excluded.

| Workers | Baseline median | Updated median | Reduction |
|---|---:|---:|---:|
| 1 | 2.6096 s | 2.5848 s | 0.95% |
| 4 | 0.9156 s | 0.8900 s | 2.80% |

Every trial produced 195,865 ally wins, 6,217,672 turns, zero limits and zero errors. Trial variation overlaps the measured improvement. These results suggest a small gain and do not establish a full rating run speedup.

## Verification

Release tests and Clippy passed. Tests cover large signed products and the wide fallback. Separate builds produced matching outcome and turn hashes over 300,000 battles and matching event trace hashes over 3,606 battles across three configurations.
