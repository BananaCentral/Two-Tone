# Hierarchical Performance Testing Standard

## Independent discovery

Reborn uses the Rust combat engine. The runner tests each candidate for 20
battles with no extra tie-break battles. Equal win rates remain tied in the
reported score groups.

- **Teammates** — Enumerate every legal team containing the subject. Use base
  stats without runes. Keep the seven highest-ranked teams.
- **Rune sets** — Test all 45 full and mixed builds with a fixed stat layout
  and three generic allies. Keep the top five builds.
- **Stat allocations** — Test each legal allocation without rune set effects,
  using three generic allies. Keep three allocations for combined testing.
  When a tie crosses the cutoff, choose representatives that are farther apart
  in stat budget units. This spreads the shortlist across the tied group.
  It does not rank one tied allocation above another. The report records each
  score group's size and number of representatives. Aurora's diversity
  comparison uses HP, Speed and both defenses, which directly affect her kit.
  Attack and Critical Chance remain legal and are tested in every allocation.

Teammate discovery uses five generic enemies at 1×, four at 1.25×, and three
at 1.5×. Rune discovery uses the same tiers. Stat discovery uses five at 1×,
four at 1.5×, and three at 2×. All discovery stages use three action policies. Each candidate uses the same seed schedule. Team discovery
rotates formation slots deterministically.

## Combined performance

Character and rune performance use generic enemies at 2×, 2.25× and 2.5×
strength. The 2× tier contains five enemies, the 2.25× tier four, and the 2.5×
tier three. All use the same generic ability kit.
The three action policies and tiers rotate across matched seeds. Discovery
continues to use 1×, 1.5× and 2× enemies with the same policies.

The full runner also evaluates combinations of the seven discovered teams,
five rune builds and three stat allocations per character on 90 validation
battles, for up to 105 configurations. Character scores average the selected
teams equally. Each team's score pools wins and battles across its tested rune
and stat combinations. Reports include the individual team results.
Rune performance compares all 45 builds across the seven teams and three stat
allocations with fixed equipment for allies, for up to 945 configurations.
The standard rune performance report lists every full set's average win rate
and each character's best full or mixed build with its win rate. Exact ties
are included. Averages pool wins and battles across selected teams and
allocations. Use `--detailed-runes` to include all mixed-build averages and
discovery details. The five-build discovery shortlist remains available for
character performance and ally equipment.

These combined scores use the same battles for selection and reporting.
Independent discovery rankings describe the fixed reference conditions above.

## Commands and reuse

Build the release library and run `python3 reborn/run_rating.py complete`.
Use `teammates`, `runes` or `stats` for independent discovery, and
`--name CHARACTER` to limit the subject. Use `--no-cache` for a fresh run.

The runner stores versioned results in `.cache/hierarchy.sqlite3` by default.
Use `results --key STAGE_KEY --limit 20 --offset 0` to inspect alternatives.
Versions include combat sources, the Rust binary, character and rune data,
encounters, policies and schedules.
