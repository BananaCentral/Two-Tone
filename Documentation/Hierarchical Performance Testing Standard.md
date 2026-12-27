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

Discovery uses generic enemies at 1×, 1.25× and 1.5× strength and three action
policies. Each candidate uses the same seed schedule. Team discovery rotates
formation slots deterministically.

## Combined performance

Character and rune performance use generic enemies at 1.25×, 1.5× and 1.75×
strength. Each tier contains four enemies with the same generic ability kit.
The three action policies and tiers rotate across matched seeds. Discovery
continues to use its 1×, 1.25× and 1.5× reference formations.

The full runner also evaluates combinations of the seven discovered teams,
five rune builds and three stat allocations per character on 90 validation
battles, for up to 105 configurations. Character scores average the selected
teams equally. Each team's score pools wins and battles across its tested rune
and stat combinations. Reports include the individual team results.
Rune performance compares all 45 builds across the seven teams and three stat
allocations with fixed equipment for allies, for up to 945 configurations.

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
