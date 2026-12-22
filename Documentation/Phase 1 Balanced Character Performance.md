# Phase 1 Balanced Character Performance

## Character Performance Test

Run `python character_performance_test.py` for character ratings with four-piece Rune sets only. Up to seven full sets per character are selected by synergy across their teams. All teammates also equip full sets. Up to three stat allocations are tested, with 10 selection seeds and 10 independent scoring seeds by default.

The default report is `Reports/phase1-character-performance.json`. Add `--no-cache` for a fresh run or `--view all` for detailed results.

## Legacy unified benchmark

Run `python phase1_balance_benchmark.py` for the unified character and Rune ratings. The default uses 20 unique seeds, with 0–9 for selection and 10–19 for scoring. The final rating is the observed team win rate.

The benchmark selects a shared pool of connected teams that maximizes total synergy while distributing appearances evenly. With the seven-character roster, nine teams provide 36 slots. Six characters receive five rated appearances and one receives six. Every appearance counts toward the corresponding character’s rating.

The benchmark selects up to seven full and seven mixed Rune builds per character using synergy across their selected formations. Every shortlisted build is tested in every one of those formations, with up to three stat allocations per wearer and formation. Selection chooses the best stat allocation for each build and the winning build for each formation. Scoring uses separate seeds.

Use `--no-cache` for a fresh run. Use `--view character` or `--view runes` to display a specific view. See the [Rune Synergy Standard](Rune%20Synergy%20Standard.md) for details.

Historical results in Reports may use earlier scoring methods and seed counts.
