# Two-Tone Turn and Cycle Standard

**Status:** Draft v0.1  
**Scope:** Cycle timing, turn progress, Speed effects, Action Advance, and Action Delay

## 1. Cycle Value

At battle initialization, calculate **Cycle Value** as the average Speed of the ally team:

```text
cycle_value = round_nearest(sum of ally Speed values ÷ number of allies)
```

Cycle Value must be greater than zero. If the calculated value is zero, battle setup is invalid.

Cycle Value is fixed for the entire battle. Speed Boosts and Slows change an entity’s effective Speed and Rotation Value, but do not recalculate Cycle Value.

## 2. Rotation Value

Each entity’s Rotation Value is its effective Speed divided by Cycle Value:

```text
rotation_value = effective_speed ÷ cycle_value
```

Rotation Value represents turn progress per cycle. Store it as an exact ratio of whole numbers; a decimal is only for display.

Examples with Cycle Value 100:

- Speed 50 gives Rotation Value 1/2, displayed as 0.5: one turn’s progress every two cycles.
- Speed 200 gives Rotation Value 2/1, displayed as 2.0: two turns’ progress per cycle.

## 3. Action progress and cycle timing

Each entity has an action-progress value, initially zero. Progress accrues continuously on the speed-based timeline at that entity’s current Rotation Value.

Whenever progress reaches 1/1, the entity becomes ready to take a turn. Taking that turn consumes 1/1 progress. Any remainder is retained. Progress can be negative when Action Delay postpones a future turn.

A cycle is one normalized interval of action time. A cycle ends after all turns scheduled within that interval have resolved; progress carries into the next cycle. A turn that reaches its threshold exactly at the cycle boundary resolves before the cycle closes.

Entities that are downed or removed from the field do not take turns or prevent a cycle from closing.

## 4. Turn order

Ready turns are ordered on a speed-based action timeline. Entities with higher effective Speed reach their next action threshold sooner. Each turn is resolved at the time its progress reaches 1/1; after the action, 1/1 progress is consumed.

If two or more turns reach readiness at the same time, their tie-break order remains to be defined.

## 5. Action Advance

Action Advance adds progress equal to its percentage of one full turn:

```text
progress_added = action_advance_percent ÷ 100
```

It changes action progress, not Rotation Value.

Examples:

- At 1/2 progress, 50% Action Advance adds 1/2 and makes the entity ready to act.
- At 1/4 progress, 50% adds 1/2 for a total of 3/4; the entity is not yet ready. 75% adds 3/4, reaching a full turn.

If Action Advance crosses a turn threshold, the resulting turn joins the action timeline immediately.

## 6. Action Delay

Action Delay subtracts progress equal to its percentage of one full turn:

```text
progress_removed = action_delay_percent ÷ 100
new_progress = current_progress - progress_removed
```

It changes action progress, not Rotation Value. Progress may become negative; the negative amount carries forward and delays the next turn.

For example, an entity at 2/1 progress has two turns’ worth of progress. A 100% Action Delay subtracts 1/1, leaving one turn ready.

## 7. Speed Boost and Slow

Speed Boost and Slow modify effective Speed for their duration. The Value Standard governs percentage stacking and whole-number rounding. Rotation Value is recalculated against the fixed Cycle Value; existing action progress is retained.

Examples with Cycle Value 100:

- Speed 50 with a 100% Speed Boost becomes Speed 100 and Rotation Value 1/1.
- Speed 100 with a 50% Slow becomes Speed 50 and Rotation Value 1/2.

Speed Boost is a buff. Slow and Action Delay are debuffs. Action Advance is a buff.

## 8. Event and value recording

Turn-order mechanics use the Event and Tag Standard:

- `battle.started` records the fixed Cycle Value and starting ally Speed values.
- `cycle.started` and `cycle.ended` mark cycle boundaries.
- `turn.progress_changed` records progress changes, including natural accrual, Action Advance, and Action Delay.
- `turn.ready`, `turn.started`, and `turn.ended` record readiness and actions.
- `turn.speed_changed` records Speed changes and the resulting Rotation Value.

Rotation and progress values are stored as exact whole-number numerator/denominator pairs, as defined by the Value Standard.

## 9. Remaining decision

- Define the tie-break order for entities whose turns become ready at exactly the same timeline time.
