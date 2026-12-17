# Phase 1 Balanced Character Performance

## Unified character and Rune view

Character ratings use the standard loadouts across each character’s four distinct teams. Rune ratings select the best full or mixed build by Elite/Boss win rate across those same teams. Both views reuse the standard-team battles. Other allies keep their standard loadouts during each Rune comparison.

| Character | Character rating | HPI | Character win rate | Best Rune build | Rune rating |
|---|---:|---:|---:|---|---:|
| Dylan | 71 | 158 | 78% | 4 Eternal Sun | 73.11% |
| Logan | 71 | 154 | 80% | 2 Eternal Sun + 2 Unity | 70.39% |
| Soul | 68 | 139 | 80% | 4 Dark Matter | 70.28% |
| Dawn | 66 | 132 | 78% | 4 Eternal Sun | 69.89% |
| Luna | 63 | 119 | 78% | 2 Dark Matter + 2 Eternal Sun | 70.12% |

## Method

The suite uses 25 seeds, nine enemy lineups and three action profiles. Each character has four distinct four-person teams in the current five-character roster. The default maximum is five teams per character for future rosters. No reordered duplicates are added. Main and substats rotate evenly across five seeds.

Character rating combines the HPI score and all-tier win rate. The HPI quota is 125. Rune rating averages Elite and Boss win rates. HPI incompletely captures defensive utility.

## Reproduce

Run `python phase1_balance_benchmark.py --workers 4 --view character`. The full report is saved to [phase1-unified-balance.json](../Reports/phase1-unified-balance.json). Display Rune results without repeating battles using `python phase1_balance_benchmark.py --from-report Reports/phase1-unified-balance.json --view runes`.

## Performance and caching

The shared standard-loadout battles retain full HPI attribution. Alternative Rune builds need only wins for their rating, so the default run skips post-battle HPI and delay shadow simulations for those builds. The actual combat rules, random streams, and 25-seed default are unchanged.

Results are cached per configuration and seed in `.cache/phase1-balance.sqlite3`. A source and Python version fingerprint invalidates cached entries when the simulator changes. Repeated runs reuse completed battles, and changing the seed range computes only missing seeds.

- Use `--no-cache` for an uncached run or `--cache-path PATH` for a different cache.
- Use `--detailed-rune-hpi` to calculate HPI for all alternative builds as well. Without it, alternative build HPI fields are empty or null.
- The default worker count respects available CPUs and is capped at eight. Use `--workers N` to override it.

## Formation selection

The benchmark ranks connected teams using the [Content Tag Standard](Content%20Tag%20Standard.md). Direct links to the rated character take priority, followed by total team links. Up to five distinct four-person teams are selected per character. The current roster has four qualifying teams per character.
