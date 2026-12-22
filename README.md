# Two-Tone

Two-Tone is a headless, turn-based combat simulator. It has no graphics. The
Python engine exposes the current battle state and legal actions so an
external player can choose actions programmatically; the player does not need
to type commands into a game UI.

## Current engine slice

The initial engine supports:

- Battle initialization at full HP, ally starting Ultimate energy, and shared
  Skill Points, including Dawn's Passive.
- Exact speed-based turn readiness, fixed Cycle Value, Action Advance, and
  simultaneous ready-turn choices surfaced to the controller.
- Phase 1 Grunt enemies Monkey, Goblin, and Slime, with Banana Peel, Pursuit, and Residue.
- Basic Attacks, Soul's Enhance and Follow Up, Dawn's Sponsor and Investment,
  Dylan's First Strike, Lethality, and Ambush, and Luna's Ricochet, Exposed,
  Vulnerability, and Meteor Shower, plus Tsunade's Momentum, Body Slam and Thrash, and Lily's Magical Shred and amplification.
- Physical, Magical, Mixed, and True damage; percentage-based defense;
  Vulnerability; hit energy; Skill Point and Ultimate energy changes.
- Mark lifecycle, timed Vulnerability sources, threshold-based execution, and
  charge-based automatic attacks.
- HP damage, Heal, Overheal, Revive, Vitality, and Stun duration countdown.
- Structured event records with mechanic IDs, tags, causal links, and resolved
  values.
- Seeded Phase 1 Grunt action selection and single-target selection through
  [enemy_controller.py](enemy_controller.py).

The enemy controller supports the expanded Phase 1 roster, including Tiger,
Unicorn and Bear. Enemy action categories use the tier's eligible 60/30/10
weights. General Slow, Action Delay and Shields remain future work.

## Character rating

Character and Rune ratings use observed team win rate. The three weighted action
profiles and fixed Phase 1 enemy lineups are defined in [rating_runner.py](rating_runner.py)
and [rating_report.py](rating_report.py). The default is 10 seeds per profile.
Detailed event traces and Wilson win-rate intervals are available.

## Programmatic interface

The engine uses only the Python standard library. A controller constructs a
battle, asks which units are ready, inspects available actions, then submits
one ally action. Use `Phase1Battle` and `run_enemy_turn()` to resolve enemy
turns with seeded decisions. The assistant can use this interface to play; the
user does not need to provide action commands.

```python
from two_tone import Battle, Stats, dawn_spec, enemy_spec, luna_spec, soul_spec

enemy = enemy_spec("enemy_1", "Training Target", Stats(100, 20, 4, 4, 20))
battle = Battle([soul_spec(), dawn_spec(), luna_spec()], [enemy])

ready = battle.ready_turns()
if battle.start_turn("soul"):
    choices = battle.available_actions("soul")
    battle.act("soul", "enhance")
    battle.act("soul", "basic", target_id="enemy_1")

state = battle.state()
events = battle.events
```

`ready_turns()` returns every unit tied at the earliest action time. The
controller selects one of them, leaving the unresolved tie-break rule explicit.

## Tests

Run `python -m unittest discover` to verify combat and benchmark behavior.

## Phase 1 ratings

Run `python rating_report.py` for win-rate ratings of a selected team across
Phase 1 encounters. Use `--team` to choose four characters.

## Phase 1 mechanics

The approved design rules for Recoil, Attack Boost, Fortified, and Bleed are in [Phase 1 Mechanics Standard](Documentation/Phase%201%20Mechanics%20Standard.md). The simulator implements these rules, including True Damage Bleed.

## Expanded Phase 1 roster

[Phase 1 Enemy Sheets](Documentation/Phase%201%20Enemy%20Sheets.md) defines Monkey, Goblin, Slime, Tiger, Unicorn and Bear. Use `phase1_enemies` with `Phase1Battle` and `run_enemy_turn` to simulate any formation. Bleed uses True Damage. Previous Grunt rating results predate the updated enemy passives.

## Rune system

The approved [Rune System Standard](Documentation/Rune%20System%20Standard.md) defines four Rune slots, three distinct 25% stats per Rune, and two- and four-Rune set abilities. [runes.py](runes.py) validates equipment and calculates stat bonuses and set strengths. Phase 1 set effects are implemented.

Run `python rune_benchmark.py` for the stat-only Phase 1 comparison. Results are in [rune-four-stat-benchmark.json](Reports/rune-four-stat-benchmark.json).

The earlier three-Rune results remain in [rune-stat-benchmark.json](Reports/rune-stat-benchmark.json) as a historical comparison.

## Benchmark performance

Benchmark commands support process pools. Set `--workers 1` for serial execution
or specify a larger worker count. Results preserve seed order.

```sh
python rating_report.py --workers 4
python rune_benchmark.py --workers 4
```

## Phase 1 Rune Set performance

Run `python rune_set_benchmark.py --workers 4` to compare active sets at fixed stats. See [Phase 1 Rune Set Performance](Documentation/Phase%201%20Rune%20Set%20Performance.md) for results and timing assumptions.

Compare four-piece and two-plus-two sets with `python rune_mixed_benchmark.py --workers 4`. See [Phase 1 Mixed Rune Sets](Documentation/Phase%201%20Mixed%20Rune%20Sets.md).

Run `python utility_benchmark.py --workers 4` to measure how disabling a
support passive or equipped Rune effect changes win rate. The benchmark uses
balanced Rune stats and paired seeds.
See [Phase 1 utility results](Reports/phase1-utility-benchmark.json).

The rating controller checks every living, unstunned ally's Ultimate at each
turn opportunity, including enemy turns. Each ready Ultimate receives one
weighted roll per opportunity. Enemy action categories retain their own policy.

Run `python balanced_rating_benchmark.py --workers 4` for the full roster
rating with evenly rotated Rune stats.
See [Phase 1 balanced ratings](Reports/phase1-balanced-character-ratings.json).

Use `--seed-count 50` for a larger validation run. Balanced Rune stat rotations repeat across the six available stats as seeds advance.


## Character Performance Test

Run `python character_performance_test.py --workers 4` to rate characters using four-piece Rune sets only. The default report is `Reports/phase1-character-performance.json`.

The test synergy-ranks up to seven full Rune sets per character across their selected teams. It tests up to three stat allocations per set, using 50 selection seeds and 50 separate scoring seeds. The final character rating is team win rate. Every teammate also uses a full set. Character output includes the highest-scoring full Rune set and its win rate across that character's teams. The report retains Rune results and candidate details for inspection.

Use `--no-cache` for a fresh run or `--view all` to display the complete report. The older unified benchmark below remains available for comparisons involving mixed sets.

## Unified Phase 1 balance benchmark

Run `python phase1_balance_benchmark.py --workers 4` once to save both character and Rune results in `Reports/phase1-unified-balance.json`. Use `--view character`, `--view runes`, or `--view all` to choose the displayed results. Add `--from-report Reports/phase1-unified-balance.json` to display saved results without simulating again.

The full benchmark selects up to seven full and seven mixed Rune builds per character using synergy across their formations. Every shortlisted build is tested in all of that character’s formations, with three stat allocations per build and formation. A shared pool of ally teams keeps character appearances balanced with a cap of seven per character. Every selected appearance counts toward each character’s rating. The full benchmark uses 100 distinct seeds, with 50 for selection and 50 for independent scoring. Scoring battles cover each build’s selection-best stats. Character and Rune ratings reuse the same battles. See the [Rune Synergy Standard](Documentation/Rune%20Synergy%20Standard.md). The benchmark caches battles by configuration and seed. Edit supported balance values in `balance_parameters.py` to reuse unaffected battles. See [Incremental Balance Testing](Documentation/Incremental%20Balance%20Testing.md). Use `--no-cache` to disable caching. See [Phase 1 Balanced Character Performance](Documentation/Phase%201%20Balanced%20Character%20Performance.md) for details.

Fresh runs reuse bounded, process-local caches for immutable equipped teams and exact speed-timeline transitions. These caches last only for the current process and do not reuse battle results. To simulate every battle again, run `python phase1_balance_benchmark.py --no-cache --workers 4`.

## Content tags and team suggestions

The [Content Tag Standard](Documentation/Content%20Tag%20Standard.md) defines searchable character, Rune and enemy tags. Run `python content_tags.py character --tag role.support` to find supports or `python content_tags.py teams --size 4 --tag role.sustain --tag dps.basic_attack` to suggest teams from declared synergies.

## Shred

The [Shred Standard](Documentation/Shred%20Standard.md) defines general, Physical and Magical Shred. Sources supply their own percentage and duration through `Battle.apply_shred`.

The [Penetration Standard](Documentation/Penetration%20Standard.md) defines general, Physical and Magical Penetration.


### Formation selection for larger rosters

For nine or more characters, the benchmark can use SciPy's MILP solver to find a maximum-synergy team pool efficiently. Install it with `python -m pip install scipy`. Without SciPy, the standard-library exact search remains available and can take substantially longer. Equally scored pools can differ between solvers.


## Cython combat engine

The Phase 1 performance commands prefer the compiled Cython combat engine when
Cython, setuptools and C and C++ compilers are available. Install the build dependencies
with `python -m pip install Cython setuptools`. The first run builds extensions
under `build/cython`; subsequent runs reuse the build while source files are
unchanged. Rebuilds reuse generated C and object files for unchanged modules in
`build/cython-generated` and `build/cython-binaries`. Battle-result caching remains
independent of compilation.

```sh
python phase1_balance_benchmark.py --no-cache --workers 4
python phase1_balance_benchmark.py --no-cache --workers 4 --python-only
```

The first command uses Cython when available. The second selects the Python
reference. Build failures are reported and fall back to Python. Standard
outcome-only battles route combat, Rune hooks, enemy behavior and turn decisions
directly through Cython handlers. A parity test disables battle methods during
the native loop to detect accidental dispatch through the reference engine.
HP, energy, effect counters and bounded turn-progress arithmetic use C types.
The engine still uses Python objects for collections, specifications, random
streams and event records. Unusual values and custom battle classes can use
reference paths. Gains depend on the workload.

A C-only combat loop handles outcome-only battles with the full Phase 1 roster
against Phase 1 enemies, with all Phase 1 Rune sets. It owns combat state in C
structures and C++ vectors and runs the battle without the GIL. The native
path supports one each of Logan, Luna, Aurora and Shade per team. State snapshots
without live effects requiring event instance IDs can also use the C-only loop.
Full event-producing battles use typed Cython action handlers and state
serialization, retaining effect IDs and the public event schema. Custom
mechanics and unsupported configurations can still use the reference engine.
On POSIX, compatibility extensions default to moderate compiler optimization
to limit build time. The C-only combat kernel retains the compiler default.
Set `CFLAGS` to override the compatibility optimization setting.
The native loop is checked against seeded reference battles
in `test_native_core.py`.
Compare timings with the same seeds, worker count and cache settings. The first
build adds compilation time.

Compare uncached battle execution without including compilation or process startup
in the timings with `python compare_cython.py --battles 900 --repeats 3`.
The comparison checks seeded outcomes and completed turn counts.


## Rust Reborn

The Rust combat prototype lives in [reborn/](reborn/). All ten Phase 1
character kits have handlers. See [Phase 1 Combat Mechanics](Documentation/Reborn%20Phase%201%20Combat%20Mechanics.md)
for shared effects, validation and limitations. The earlier slice is documented in
[Combat Mechanics Part 2](Documentation/Reborn%20Combat%20Mechanics%20Part%202.md).

```sh
cargo test --manifest-path reborn/Cargo.toml --offline
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --characters --battles 1000000 --workers 4
```

Run the broader combat fixture with

```sh
cargo run --release --manifest-path reborn/Cargo.toml --offline --bin reborn-bench -- --roster --battles 100000 --workers 4
```

### Reborn development checks

For new mechanics and features, follow the [Feature Optimization Standard](Documentation/Reborn%20Feature%20Optimization%20Standard.md). Run `python3 reborn/check_change.py` for release tests and reference fixture validation.

### Reborn Speed Efficiency

Reborn uses fixed-duration cycles and independent Speed Efficiency for each
unit. See the [Speed Efficiency Standard](Documentation/Speed%20Efficiency%20Standard.md)
for the formula, Rune values, modifiers and timing rules. The Python legacy
engine retains its historical timing.
