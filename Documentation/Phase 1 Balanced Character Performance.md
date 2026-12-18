# Phase 1 Balanced Character Performance

## Current benchmark

Run `python phase1_balance_benchmark.py` for the unified character and Rune ratings. The default uses 20 unique seeds, with 0–9 for selection and 10–19 for scoring. The final rating is the observed team win rate.

The benchmark tests up to five full and five mixed Rune builds, with up to three stat allocations per wearer and formation. Selection chooses the best stat allocation for each build and the winning build for each formation. Scoring uses separate seeds. Joint validation tests selected builds together using the scoring seeds.

Use `--no-cache` for a fresh run. Use `--view character` or `--view runes` to display a specific view. See the [Rune Synergy Standard](Rune%20Synergy%20Standard.md) for details.

Historical results in Reports may use earlier scoring methods and seed counts.
