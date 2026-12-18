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

The draft method for testing full team compositions, averaging individual character ratings across teams, calculating HPI quotas, applying three weighted action tests, and combining HPI with Win Rate is documented in [Character Performance and HPI Rating Standard](Documentation/Character%20Performance%20and%20HPI%20Rating%20Standard.md). The [rating_runner.py](rating_runner.py) runs Phase 1 battles under the three weighted action profiles. It uses the standardized allied single-target weights, paired seeds, independent random streams, compact aggregates, and a Wilson interval for Win Rate. Detailed event traces are optional. The Phase 1 default uses 25 paired seeds (0–24) per profile. The [reference_quota.py](reference_quota.py) runner calculates Base Mechanics face-value quotas using the same 25-seed default. Run `python reference_quota.py --grunts monkey monkey monkey monkey monkey` to inspect the result. It models reference actions as single-target True Damage using shape-averaged multipliers. The [hpi_attribution.py](hpi_attribution.py) layer attributes observed HP loss to direct damage and enabling sources using fixed-path replays. It covers Sponsor, Vulnerability, shared SP, energy, and action advances. It preserves observed targets and does not simulate alternative actions. Phase 1 scoring is available through `rating_report.py`. The expanded report covers Grunts, Elites and Bosses.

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

Run `python -m unittest -v` to verify reference quotas and HPI attribution.

## Phase 1 ratings

Run `python rating_report.py` to calculate HPI and win-rate ratings across the expanded Phase 1 encounters. See [Phase 1 Character Ratings](Documentation/Phase%201%20Character%20Ratings.md) for results and benchmark limitations.

## Phase 1 mechanics

The approved design rules for Recoil, Attack Boost, Fortified, and Bleed are in [Phase 1 Mechanics Standard](Documentation/Phase%201%20Mechanics%20Standard.md). The simulator implements these rules, including True Damage Bleed.

## Expanded Phase 1 roster

[Phase 1 Enemy Sheets](Documentation/Phase%201%20Enemy%20Sheets.md) defines Monkey, Goblin, Slime, Tiger, Unicorn and Bear. Use `phase1_enemies` with `Phase1Battle` and `run_enemy_turn` to simulate any formation. Bleed uses True Damage. Previous Grunt rating results predate the updated enemy passives.

## Rune system

The approved [Rune System Standard](Documentation/Rune%20System%20Standard.md) defines four Rune slots, three distinct 25% stats per Rune, and two- and four-Rune set abilities. [runes.py](runes.py) validates equipment and calculates stat bonuses and set strengths. Phase 1 set effects are implemented.

Run `python rune_benchmark.py` for the stat-only Phase 1 comparison. Results are in [rune-four-stat-benchmark.json](Reports/rune-four-stat-benchmark.json).

The earlier three-Rune results remain in [rune-stat-benchmark.json](Reports/rune-stat-benchmark.json) as a historical comparison.

## Benchmark performance

Both benchmark commands run independent seeded battles in a process pool by
default, using up to four workers. Set the worker count explicitly as needed.

```sh
python rating_report.py --workers 4
python rune_benchmark.py --workers 4
python rating_report.py --workers 1  # serial execution
```

The pool preserves seed order and uses the same battle engine, HPI attribution,
and reference quotas as serial execution. Exact integer ratio rounding avoids
floating-point differences. Runtime depends on available CPU capacity and
process startup overhead. The Python APIs default to one worker; pass
`workers=4` to `evaluate_team`, `run_phase1`, or `run_rune_benchmark` to
enable parallel execution.

## Phase 1 Rune Set performance

Run `python rune_set_benchmark.py --workers 4` to compare active sets at fixed stats. See [Phase 1 Rune Set Performance](Documentation/Phase%201%20Rune%20Set%20Performance.md) for results and timing assumptions.

Compare four-piece and two-plus-two sets with `python rune_mixed_benchmark.py --workers 4`. See [Phase 1 Mixed Rune Sets](Documentation/Phase%201%20Mixed%20Rune%20Sets.md).

Run `python utility_benchmark.py --workers 4` to measure how disabling a
support passive or equipped Rune effect changes win rate. The benchmark uses
balanced Rune stats and paired seeds. Results are separate from HPI scores.
See [Phase 1 utility results](Reports/phase1-utility-benchmark.json).

The rating controller checks every living, unstunned ally's Ultimate at each
turn opportunity, including enemy turns. Each ready Ultimate receives one
weighted roll per opportunity. Enemy action categories retain their own policy.

Run `python balanced_rating_benchmark.py --workers 4` for the full roster
rating with evenly rotated Rune stats and a matching Rune-stat reference quota.
See [Phase 1 balanced ratings](Reports/phase1-balanced-character-ratings.json).

Use `--seed-count 50` for a larger validation run. The five balanced Rune stat rotations each receive five seeds at the default count.


## Unified Phase 1 balance benchmark

Run `python phase1_balance_benchmark.py --workers 4` once to save both character and Rune results in `Reports/phase1-unified-balance.json`. Use `--view character`, `--view runes`, or `--view all` to choose the displayed results. Add `--from-report Reports/phase1-unified-balance.json` to display saved results without simulating again.

The full benchmark tests up to three full and three mixed Rune builds, each with three stat allocations per character and formation. Ally teams are balanced by character exposure. The default 10 seeds are split into five for selection and five for scoring. Scoring battles cover each build’s selection-best stats. A joint run checks selected builds together on the scoring seeds. Character and Rune ratings reuse the same battles. See the [Rune Synergy Standard](Documentation/Rune%20Synergy%20Standard.md). The benchmark caches battles by configuration and seed. Use `--no-cache` to disable caching. See [Phase 1 Balanced Character Performance](Documentation/Phase%201%20Balanced%20Character%20Performance.md) for details.

Fresh runs reuse bounded, process-local caches for immutable equipped teams and exact speed-timeline transitions. These caches last only for the current process and do not reuse battle results. To simulate every battle again, run `python phase1_balance_benchmark.py --no-cache --workers 4`.

## Content tags and team suggestions

The [Content Tag Standard](Documentation/Content%20Tag%20Standard.md) defines searchable character, Rune and enemy tags. Run `python content_tags.py character --tag role.support` to find supports or `python content_tags.py teams --size 4 --tag role.sustain --tag dps.basic_attack` to suggest teams from declared synergies.

## Shred

The [Shred Standard](Documentation/Shred%20Standard.md) defines general, Physical and Magical Shred. Sources supply their own percentage and duration through `Battle.apply_shred`.

The [Penetration Standard](Documentation/Penetration%20Standard.md) defines general, Physical and Magical Penetration.
