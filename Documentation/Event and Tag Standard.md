# Two-Tone Event and Tag Standard

**Status:** Draft v0.4
**Scope:** Event records and mechanic tags for battle simulation

## 1. Purpose

This standard defines how the simulator records what happens during a battle. Every mechanic must be traceable: what caused an effect, what it affected, how much changed, when it happened, and how long it lasts.

Tags classify events. Structured fields store actors, targets, amounts, timing, and duration. A tag such as `effect.damage` must not encode a value such as “18 HP” or “two turns.”

## 2. Core rule

Every mechanic is registered with a unique `mechanic_id` and a fixed set of tags. Every resolved action produces an action-result event, and every resulting state change produces an effect event.

A mechanic can produce several events. An area attack, for example, produces one damage event per target.

## 3. Registered mechanic

Each mechanic definition contains:

| Field | Meaning |
|---|---|
| `mechanic_id` | Stable identifier, such as `basic_attack` or `poison` |
| `tags` | Classification tags used by events from this mechanic |
| `event_types` | Types of events this mechanic can produce |
| `duration_policy` | Required only if the mechanic creates a lasting effect |
| `speed_effect_percent` | For Speed Boost or Slow: whole-number percentage that modifies Speed |
| `action_progress_percent` | For Action Advance or Action Delay: whole-number progress adjustment |
| `ability_type` | For damaging abilities: `passive`, `basic_attack`, `skill`, or `ultimate` |
| `target_side` | For targeted abilities: `ally` or `enemy` |
| `target_shape` | For damaging abilities: `single`, `blast`, or `aoe` |
| `damage_distribution` | For damaging abilities: `full` or `distributed` |
| `multiplier_quarters` | For damaging abilities: multiplier stored as integer quarter-units |

## 4. Required event fields

Every event has:

| Field | Meaning |
|---|---|
| `schema_version` | Version of this event format |
| `event_id` | Unique event identifier |
| `battle_id` | Battle this event belongs to |
| `sequence` | Monotonically increasing order within the battle |
| `round`, `turn_id` | When it happened |
| `cycle_id`, `cycle_number` | Required for cycle and turn-order events |
| `cycle_value` | Fixed positive whole-number reference for the battle; recorded at battle start |
| `rotation_value` | For turn-order events: exact numerator/denominator ratio |
| `action_progress` | For progress events: exact numerator/denominator ratio; may be negative |
| `event_type` | Canonical name for the event |
| `mechanic_id` | Mechanic that produced the event |
| `damage_type` | Required for `health.damage`; one of `physical`, `magical`, `mixed`, or `true` |
| `target_shape` | For ability damage events: `single`, `blast`, or `aoe` |
| `damage_distribution` | For ability damage events: `full` or `distributed` |
| `multiplier_quarters` | For ability damage events: multiplier used, stored as integer quarter-units |
| `actor_id` | Unit or system process that triggered it |
| `credit_source_id` | Unit credited for the effect; may differ from `actor_id` |
| `target_id` | Unit affected; one target per effect event |
| `tags` | Registered mechanic tags plus relevant context tags |
| `caused_by` | Event or action IDs that led to this one |
| `amount` | Values relevant to the event |
| `state_change` | Field changed, with before and after values |
| `duration` | Required for lasting effects; otherwise `null` |

## 5. Event names

Use lowercase dot-separated names from a controlled registry:

- Actions: `action.resolved`
- Health: `health.damage`, `health.heal`, `health.overheal`, `health.revive_restore`, `health.max_changed`, `health.current_changed`
- Unit state: `unit.knocked_out`, `unit.revived`, `unit.removed`
- Lasting effects: `status.applied`, `status.ticked`, `status.refreshed`, `status.removed`, `status.expired`
- Battle: `battle.started`
- Cycles: `cycle.started`, `cycle.ended`
- Turn order: `turn.speed_changed`, `turn.progress_changed`, `turn.ready`, `turn.started`, `turn.ended`
- Resources: `resource.changed`

`action.resolved` records the outcome, such as `hit`, `miss`, `blocked`, or `cancelled`. Effect events record the actual changes caused by that action. An invalid command is rejected before becoming a battle event.

## 6. Tag categories

Tags come from a fixed, versioned catalog:

- `domain.*` — `domain.health`, `domain.status`, `domain.turn_order`, `domain.resource`
- `damage.*` — `damage.physical`, `damage.magical`, `damage.mixed`, `damage.true`
- `effect.*` — `effect.damage`, `effect.heal`, `effect.overheal`, `effect.vitality`, `effect.shield`, `effect.buff`, `effect.debuff`, `effect.mark`, `effect.execute`, `effect.control`, `effect.knockout`, `effect.revival`, `effect.action_advance`, `effect.action_delay`, `effect.speed_boost`, `effect.slow`
- `target.*` — `target.self`, `target.ally`, `target.enemy`, `target.team`, `target.area`, `target.single`, `target.blast`, `target.aoe`
- `distribution.*` — `distribution.full`, `distribution.distributed`
- `trigger.*` — `trigger.action`, `trigger.passive`, `trigger.turn_start`, `trigger.turn_end`, `trigger.cycle_start`, `trigger.cycle_end`, `trigger.status_tick`, `trigger.reaction`
- `metric.*` — `metric.hp_loss`, `metric.hp_restored`, `metric.overheal_added`, `metric.damage_prevented`, `metric.units_knocked_out`, `metric.units_revived`, `metric.actions_denied`, `metric.turns_advanced`, `metric.turns_delayed`

Phase 1 also uses `effect.dot` for Damage over Time, `effect.fortified` and `effect.attack_boost` for the corresponding Buffs, and `toll.recoil` as the Recoil mechanic ID. DoT events link to the source stack and record the actual HP loss. Fortified is a Buff and is capped at 50% combined reduction.

A Mark is tracked as a lasting effect using `effect.mark`; the Mark itself is not a debuff and must not receive `effect.debuff`. A Mark may grant a separate debuff, such as Vulnerability; record the Mark and debuff as distinct linked effects with their own effect instance IDs. Vulnerability uses `effect.debuff`. Mark and debuff durations use the standard duration fields. An Execute removes an enemy or downs an ally when its current HP reaches the mechanic's configured threshold; record the result with `effect.execute` and link it to the attack that caused the threshold check.

Critical damage events include the `effect.critical` tag and record the critical multiplier in their amount metadata.

Every effect event must have one `domain.*` tag and one `effect.*` tag. A `health.damage` event must also have exactly one `damage.*` tag matching its `damage_type` field. Ability damage events must have matching target-shape and distribution tags for their `target_shape` and `damage_distribution` fields, and record the `multiplier_quarters` used. Target and trigger tags describe how this particular event occurred. Metric tags identify events that can contribute to performance analysis.

Mechanics declare their stable tags; events inherit those tags and add the applicable target and trigger tags. Unknown tags or unregistered mechanics fail validation.

## 7. Amounts and state changes

All stored, resolved, displayed, and event-recorded numeric values must be whole numbers. Percentage values are integers, with `20` meaning 20%. When a calculation produces a fractional value, round to the nearest whole number; an exact `.5` rounds up. Apply rounding when a calculated value becomes a gameplay value or event amount.

For damage, record:

- `calculated`: damage after Attack and multiplier (and distributed splitting), before Defense
- `after_defense`: whole-number damage after Defense; True damage has no Defense reduction
- `vulnerability_percent`: the sum of active Vulnerability sources used
- `final_before_hp_cap`: damage after Vulnerability and before the HP cap
- `prevented`: nonnegative amount reduced by Defense
- `vulnerability_bonus`: added damage from Vulnerability
- `applied`: actual HP removed, capped at the target’s remaining HP
- `overkill`: final damage in excess of remaining HP; it never carries over

For healing, record:

- `requested`: healing attempted
- `applied`: actual HP restored, capped at the target’s missing HP
- `unapplied`: healing that could not be applied because the target was already at or above max HP

Overheal records the total effect amount and splits it into the portion that fills missing HP and the portion added above max HP. Vitality records max-HP and current-HP changes as linked events; the current-HP change is not tagged as healing.

The `state_change` before and after values must agree with the applied amount. This lets performance analysis count actual HP loss or restoration without inflating results through overkill or overhealing.

## 8. Duration and cause tracking

Lasting effects use a duration object, for example:

```json
{
  "value": 2,
  "unit": "target_turns",
  "tick_at": "turn_start",
  "remaining": 2
}
```

Each lifecycle event for the same effect shares an `effect_instance_id`. The `caused_by` field links an effect back to its action and earlier events. For a damage-over-time tick, `actor_id` can identify the trigger while `credit_source_id` identifies the unit that applied the effect. Source-derived damage, such as Ricochet, records its source percentage and the actual HP loss used as its basis; overkill is excluded.

## 9. Example damage event

```json
{
  "schema_version": "1.0",
  "event_id": "evt_0018",
  "battle_id": "battle_01",
  "sequence": 18,
  "round": 2,
  "turn_id": "turn_07",
  "event_type": "health.damage",
  "mechanic_id": "basic_attack",
  "damage_type": "physical",
  "target_shape": "single",
  "damage_distribution": "full",
  "multiplier_quarters": 4,
  "actor_id": "unit_a1",
  "credit_source_id": "unit_a1",
  "target_id": "enemy_b2",
  "tags": [
    "domain.health",
    "effect.damage",
    "damage.physical",
    "target.enemy",
    "target.single",
    "distribution.full",
    "trigger.action",
    "metric.hp_loss"
  ],
  "caused_by": ["action_07"],
  "amount": {
    "calculated": 25,
    "prevented": 5,
    "after_defense": 20,
    "vulnerability_percent": 0,
    "vulnerability_bonus": 0,
    "final_before_hp_cap": 20,
    "applied": 20,
    "overkill": 0,
    "attacker_attack": 20,
    "physical_defense": 4,
    "defense_factor": {"numerator": 4, "denominator": 5},
    "unit": "HP"
  },
  "state_change": {
    "field": "current_hp",
    "before": 60,
    "after": 40
  },
  "duration": null
}
```

## 10. Validation invariants

- Event sequence numbers increase and events are append-only.
- Every referenced actor, target, action, mechanic, and parent event must exist, except for an explicitly defined system actor.
- Every event uses a registered event type and registered tags.
- `cycle_value` is positive and does not change during a battle.
- Turn-order ratios use exact integer numerator/denominator pairs; progress events record before and after ratios.
- Every `health.damage` event has exactly one valid `damage_type` and its matching `damage.*` tag.
- Ability damage events have valid `target_shape`, `damage_distribution`, and `multiplier_quarters` values with matching tags.
- Amounts and state changes must agree.
- Persistent effects must declare a duration policy and an effect instance ID.
- Mark lifecycle events use `effect.mark`; a Mark itself never receives `effect.debuff`. A debuff granted by a Mark is a separately linked `effect.debuff` instance.
- Vulnerability sources are additive, separately tracked debuff instances; damage events record their combined percentage.
- Execution outcomes use `effect.execute`.
- Battle summaries and character ratings are derived from the event log, not separately maintained counters.

## Phase 1 Echo

Echo uses `mechanic.echo` with `trigger.reaction`, `target.aoe`, and `distribution.distributed`. Its damage events use `damage.true`. Record the source damage event IDs, combined actual HP loss, Echo percentage, pool, and each target’s share. Echo cannot trigger itself.

## Phase 1 Amplification

Use `effect.amplification` on Amplification application and removal events. Record each source and percentage. Damage events retain the combined Amplification percentage and the damage before Amplification for inspection.

Shred uses `effect.debuff` and `effect.shred`. Physical and Magical Shred also use `effect.physical_shred` and `effect.magical_shred` respectively. General Shred uses both subtype tags. See the [Shred Standard](Shred%20Standard.md) for lifecycle and source tracking.
