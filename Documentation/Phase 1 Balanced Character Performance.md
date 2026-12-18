# Phase 1 Balanced Character Performance

## Unified character and Rune view

Character ratings use the standard loadouts across each character’s five distinct teams. Rune ratings select the best full or mixed build by Elite/Boss win rate across those same teams. Both views reuse the standard-team battles. Other allies keep their standard loadouts during each Rune comparison.

| Character | Character rating | HPI | Character win rate | Best Rune build | Rune rating |
|---|---:|---:|---:|---|---:|
| Logan | 72 | 159 | 80% | 2 Unity + 2 Eternal Sun | 70.80% |
| Dylan | 71 | 161 | 77% | 4 Eternal Sun | 70.22% |
| Dawn | 69 | 143 | 80% | 4 Eternal Sun | 75.34% |
| Soul | 68 | 142 | 79% | 4 Eternal Sun | 70.53% |
| Luna | 66 | 136 | 77% | 2 Dark Matter + 2 Eternal Sun | 68.22% |
| Tsunade | 51 | 61 | 78% | 2 Dark Matter + 2 Eternal Sun | 68.80% |

## Method

The default suite uses 25 seeds, nine enemy lineups and three action profiles. Each character uses five distinct four-person teams from the current six-character roster. The default maximum is five teams per character. No reordered duplicates are added. Main and substats use five rotations, each repeated five times across the 25 seeds.

Character rating combines the HPI score and all-tier win rate. The HPI quota in this run is 125. Rune rating averages Elite and Boss win rates. HPI incompletely captures defensive utility.

## Reproduce

Run `python phase1_balance_benchmark.py --workers 4 --view character`. The full report is saved to [phase1-unified-balance.json](../Reports/phase1-unified-balance.json). Display Rune results without repeating battles using `python phase1_balance_benchmark.py --from-report Reports/phase1-unified-balance.json --view runes`.

## Performance and caching

The shared standard-loadout battles retain full HPI attribution. Alternative Rune builds need only wins for their rating, so the default run skips post-battle HPI and delay shadow simulations for those builds. The actual combat rules, random streams, are unchanged; the default is 25 seeds.

Results are cached per configuration and seed in `.cache/phase1-balance.sqlite3`. Combat and reference entries use separate dependency fingerprints. Relevant simulator changes invalidate affected entries. Documentation, unused catalog edits and unrelated scripts preserve cached battles. Dynamic imports fall back to a conservative full-source fingerprint. The new cache schema starts cold once. Repeated runs reuse completed battles, and changing the seed range computes only missing seeds.

- Use `--no-cache` for an uncached run or `--cache-path PATH` for a different cache.
- Use `--detailed-rune-hpi` to calculate HPI for all alternative builds as well. Without it, alternative build HPI fields are empty or null.
- The default worker count respects available CPUs and is capped at eight. Use `--workers N` to override it.

## Formation selection

The benchmark ranks connected teams using the [Content Tag Standard](Content%20Tag%20Standard.md). Teams rank by total directed synergy links, with stable IDs breaking ties. Up to five distinct four-person teams are selected per character. The current roster supplies five selected teams per character.

## Fast execution

Outcome-only and reference battles retain the event fields needed by combat while omitting report metadata. Full HPI and trace requests retain complete events. HPI attribution reuses the validated damage replay when no external sources or gates need a separate replay.

A 25-seed run can reuse the first 10 cached seeds and compute only the remaining 15. Use `--seed-count 10` for a shorter preview. A complete cached run still returns the same report.
