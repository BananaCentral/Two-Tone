# Two-Tone Damage Type Standard

**Status:** Draft v0.1  
**Scope:** Damage types and their interaction with Physical and Magical Defense

## 1. Damage type

Every damaging mechanic declares exactly one `damage_type`:

- `physical`
- `magical`
- `mixed`
- `true`

A `health.damage` event records the same type and receives its corresponding tag: `damage.physical`, `damage.magical`, `damage.mixed`, or `damage.true`. The mechanic’s `damage_type` is authoritative; the event tag is generated from it.

## 2. Defense calculation

Defense is a flat reduction from incoming damage. Apply the matching defense before reducing the target’s HP:

```text
Physical:
damage_after_defense = max(0, incoming_damage - physical_defense)

Magical:
damage_after_defense = max(0, incoming_damage - magical_defense)

Mixed:
physical_reduction = round_nearest(physical_defense ÷ 2)
magical_reduction = round_nearest(magical_defense ÷ 2)
damage_after_defense = max(0, incoming_damage - physical_reduction - magical_reduction)

True:
damage_after_defense = incoming_damage
```

Use the Value Standard’s nearest-whole-number rule, with `.5` rounding up, for each Mixed defense contribution.

## 3. Examples

- 20 Physical damage against 4 Physical Defense deals **16**.
- 20 Magical damage against 4 Magical Defense deals **16**.
- 20 Mixed damage against 4 Physical and 4 Magical Defense deals **16**: each defense contributes 2 reduction.
- 20 True damage is unchanged by either defense.

Damage cannot be reduced below zero. Overkill is handled by the HP Standard and does not carry over to another target.

## 4. Scope

This standard defines the interaction with Physical and Magical Defense. Whether shields or other mitigation can reduce True damage remains for those mechanics to define.
