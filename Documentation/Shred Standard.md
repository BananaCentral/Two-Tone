# Two-Tone Shred Standard

## Definition

Shred is a debuff that reduces an entity's Defense. Each source specifies its percentage and duration.

| Type | Physical Defense | Magical Defense |
|---|---|---|
| Shred | Reduced | Reduced |
| Physical Shred | Reduced | Unchanged |
| Magical Shred | Unchanged | Reduced |

## Calculation

The simulator adds active Shred percentages separately for each Defense type and applies the total to the target's base Defense. Each resulting Defense stat rounds to a whole number.

```text
effective defense = round_nearest(base defense × (100 − shred percent) / 100)
```

For example, 25% Shred changes 12 Physical and 8 Magical Defense to 9 and 6. A separate 25% Physical Shred changes those values to 6 and 6.

Apply [Penetration](Penetration%20Standard.md) using the target's original Defense. Mixed damage averages the two resulting defenses. True damage bypasses both defenses and receives no benefit from Shred.

## Duration and stacking

Each application is an independent debuff instance with its own source and duration. The duration ticks at the start of the target's turns. Expired instances are removed. The current implementation adds percentages with no global cap. Individual sources can enforce their own stacking or refresh rules.

## Events and attribution

Record `effect.debuff` and `effect.shred` with `effect.physical_shred`, `effect.magical_shred`, or both. Record the source, target, percentage, duration and effective Defense changes. Link the instance to the originating ability.

Damage replay records active Shred sources so HPI can credit the source for additional observed damage. Use `Battle.apply_shred(target_id, percent, turns, source_id, kind="both")` to apply it. Valid kinds are `both`, `physical` and `magical`.

No existing character or enemy receives Shred automatically.
