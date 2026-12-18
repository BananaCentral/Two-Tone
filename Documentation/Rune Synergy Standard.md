# Rune Synergy Standard

## Team loadouts

The full benchmark equips every team member with four Runes. Tag affinities shortlist up to five legal four-piece and two-plus-two builds per wearer and formation. Each build is tested with up to three stat allocations. Other allies retain their recommended loadouts during that comparison.

Rune trigger compatibility is checked first. Each matching kit or teammate affinity contributes one vote. A full set contributes two copies of its affinity score, while a mixed set contributes one score from each set. Distinct matched links break ties, followed by stable Rune IDs.

## Rune stats

Attack is favored for DPS kits, HP for support, Shield or Vitality kits, and Speed for turn frequency. Hybrid kits can favor all three. Remaining distinct slots favor HP for DPS or Attack for support. Each Rune has three distinct stats, each worth 25% of its baseline value. The allocator balances relative gains in the preferred stats using the character's base stats, with seed-based tie rotation.

The allocation is identical for a character and seed across set choices. Tie rotations repeat across the default 25 seeds. The independent reference quota retains its balanced stat-only setup.

## Reporting

Character ratings pool the winning combination from each formation. Rune ratings reuse the same battles and pool Elite/Boss wins for each build's highest-rated stat allocation per tested formation. The representative build is the most frequently winning build. The report includes all candidates and their formation coverage.

Extend `AFFINITIES` when adding a Rune or a new interaction. Ability requirements must occur on the same ability. Update kit tags when mechanics change and verify the recommendations with controlled combat tests as needed.

Thorns gains affinities when the wearer can Shield themselves, Taunt, increase their own maximum HP through Vitality, or heal through Siphon. Self-targeting effects are identified by their effect tag and `target.self` on the same ability. Taunt draws eligible attacks toward the shielded wearer, creating more opportunities for Reflect. Reflected damage that removes HP can trigger Siphon. Shields from other teammates remain a separate affinity.

## Full benchmark

Run `python phase1_balance_benchmark.py` to test up to five tag-ranked full or mixed builds and three distinct stat allocations per wearer and formation. Each candidate replaces only that wearer's build and stats. The other three allies retain their recommended, fully equipped loadouts. Identical team loadouts share battles. Use `--stat-count 1` or `--stat-count 2` for a smaller comparison.

The shortlist caches individual seeds by default in `.cache/equal-stat-shortlist.sqlite3`. Use `--no-cache` for a fresh run or `--cache-path` to choose another database. Worker count defaults to the available CPU budget, capped at eight. Workers return aggregated results while the cache retains individual seeds. The default remains 25 seeds and the full candidate cross-product.

Stat candidates start with the character-focused allocation. Additional candidates replace the fallback stat on two Runes with Physical or Magical Defense. Duplicate total bonuses are removed. Each candidate uses four legal Runes with three equally valued stats each.

Candidates rank by the same combined HPI and win-rate score used for characters, with raw HPI, win rate and tag rank breaking ties. Character ratings pool the winning candidate from each formation. The report lists every tested candidate and the winners by team. The representative winner's Rune rating averages Elite and Boss wins in its winning contexts.

The benchmark selects the best Rune and stat combination using the same seeds used for reporting. Scores can be optimistic. Winning builds are not jointly resimulated, so the character ratings describe one-wearer changes against the baseline teammates.
