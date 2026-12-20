# Rune Synergy Standard

## Team loadouts

The full benchmark equips every team member with four Runes. Tag affinities shortlist up to five legal four-piece builds and five legal two-plus-two builds once per wearer across all of their selected formations. Every shortlisted build is tested in each of those formations. Each build is tested with up to three stat allocations on selection seeds. Only its best stat allocation needs scoring battles. Other allies retain their recommended loadouts during that comparison.

Rune trigger compatibility is checked first. Each matching kit or teammate affinity contributes one vote per formation. Scores are summed across the wearer's selected formations. A full set contributes two copies of its affinity score per formation, while a mixed set contributes one score from each set. Distinct matched links across formations break ties, followed by stable Rune IDs. Battle results do not influence the synergy shortlist.

## Rune stats

Attack and Critical Chance are favored for DPS kits, HP for support, Shield or Vitality kits, and Speed for turn frequency. Hybrid kits can favor all three. Remaining distinct slots favor HP for DPS or Attack for support. Each Rune has three distinct stats, each worth 25% of its baseline value. The allocator balances relative gains in the preferred stats using the character's base stats, with seed-based tie rotation.

The allocation is identical for a character and seed across set choices. Tie rotations repeat every six seeds. The default full benchmark uses 20 seeds.

## Reporting

Character ratings pool scoring-seed results for the combination selected in each formation. Rune ratings score each build's stat allocation chosen on selection seeds. The representative build is the most frequently winning build. The report includes all candidates and their formation coverage.

Extend `AFFINITIES` when adding a Rune or a new interaction. Ability requirements must occur on the same ability. Update kit tags when mechanics change and verify the recommendations with controlled combat tests as needed.

Thorns gains affinities when the wearer can Shield themselves, Taunt, increase their own maximum HP through Vitality, or heal through Siphon. Self-targeting effects are identified by their effect tag and `target.self` on the same ability. Taunt draws eligible attacks toward the shielded wearer, creating more opportunities for Reflect. Reflected damage that removes HP can trigger Siphon. Shields from other teammates remain a separate affinity.

## Full benchmark

Run `python phase1_balance_benchmark.py` to test up to five tag-ranked full builds, five tag-ranked mixed builds, and three distinct stat allocations per wearer and formation. Each candidate replaces only that wearer's build and stats. The same shortlist is used in every formation for that wearer. The other three allies retain their recommended, fully equipped loadouts. Identical team loadouts share battles. A shared pool of connected teams maximizes total synergy subject to even appearance limits. Every selected appearance counts toward each member’s rating. With seven characters, nine four-person teams give six characters five appearances and one character six. All six appearances count for that character. Use `--stat-count 1` or `--stat-count 2` for a smaller comparison.

The shortlist caches individual seeds by default in `.cache/equal-stat-shortlist.sqlite3`. Use `--no-cache` for a fresh run or `--cache-path` to choose another database. Worker count defaults to the available CPU budget, capped at eight. Workers return aggregated results while the cache retains individual seeds. The full benchmark defaults to 20 seeds.

Stat candidates start with the character-focused allocation. Additional candidates replace the fallback stat on two Runes with Physical or Magical Defense. Duplicate total bonuses are removed. Each candidate uses four legal Runes with three equally valued stats each.

Candidates rank by team win rate on selection seeds, with tag rank and stat rank breaking ties. Character ratings pool scoring results for the selected candidate from each formation. The report lists every tested candidate and the winners by team. Rune ratings use wins divided by battles across all encounters in each build's tested formations.

The default 20 seeds are split into selection seeds 0–9 and scoring seeds 10–19. All candidates use the same split. Every stat allocation is tested during selection. Scoring runs only the selection-best stat allocation for each build and formation. Identical setups share results. Candidate rows without scoring results have null scoring metrics and retain their selection metrics. Selection metrics choose builds and stats, and scoring metrics use the held-out seeds. The nine fixed enemy lineups remain unchanged. Custom runs split the supplied seed sequence in half, with an extra scoring seed when the count is odd. At least two distinct seeds are required.

Published character ratings are ordered by descending win rate. Rune ratings are ordered by descending overall win rate across all encounters. Ties use alphabetical names. Candidate results display scoring win rates, with selection rank and the selected build recorded separately.
