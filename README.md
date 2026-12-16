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
  Vulnerability, and Meteor Shower.
- Physical, Magical, Mixed, and True damage; percentage-based defense;
  Vulnerability; hit energy; Skill Point and Ultimate energy changes.
- Mark lifecycle, timed Vulnerability sources, threshold-based execution, and
  charge-based automatic attacks.
- HP damage, Heal, Overheal, Revive, Vitality, and Stun duration countdown.
- Structured event records with mechanic IDs, tags, causal links, and resolved
  values.
- Seeded Phase 1 Grunt action selection and single-target selection through
  [enemy_controller.py](enemy_controller.py).

The enemy controller applies Monkey, Goblin, and Slime Passives after attacks
and selects a random living ally for each single-target Grunt attack. Grunts
have only a Basic Attack, so the documented 60/30/10 category weights reduce
to Basic every time. Elite and Boss behavior is not implemented yet.
General status stacking, Speed Boost, Slow, Action Delay, Shields, and other
mechanics can be added as their rules are defined.

## Character rating

The draft method for testing full team compositions, averaging individual character ratings across teams, calculating HPI quotas, applying three weighted action tests, and combining HPI with Win Rate is documented in [Character Performance and HPI Rating Standard](Documentation/Character%20Performance%20and%20HPI%20Rating%20Standard.md). The [rating_runner.py](rating_runner.py) runs Phase 1 Grunt battles under the three weighted action profiles. It uses the standardized allied single-target weights, paired seeds, independent random streams, compact aggregates, and a Wilson interval for Win Rate. Detailed event traces are optional. The Phase 1 pilot uses 100 paired seeds (0–99) per profile. The [reference_quota.py](reference_quota.py) runner calculates Base Mechanics face-value quotas using 100 paired seeds per profile. Run `python reference_quota.py --grunts monkey monkey monkey monkey monkey` to inspect the result. It models reference actions as single-target True Damage using shape-averaged multipliers. The [hpi_attribution.py](hpi_attribution.py) layer attributes observed HP loss to direct damage and enabling sources using fixed-path replays. It covers Sponsor, Vulnerability, shared SP, energy, and action advances. It preserves observed targets and does not simulate alternative actions. Final character ratings still need quota scoring and a complete benchmark configuration. Elite and Boss kits remain undefined.

## Programmatic interface

The engine uses only the Python standard library. A controller constructs a
battle, asks which units are ready, inspects available actions, then submits
one ally action. Use `Phase1Battle` and `run_enemy_turn()` to resolve Grunt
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

Run `python rating_report.py` to calculate final HPI and win-rate ratings. See [Phase 1 Character Ratings](Documentation/Phase%201%20Character%20Ratings.md) for the provisional results and benchmark limitations.

## Phase 1 mechanics

The approved design rules for Recoil, Attack Boost, Fortified, and Bleed are in [Phase 1 Mechanics Standard](Documentation/Phase%201%20Mechanics%20Standard.md). These rules await engine implementation.
