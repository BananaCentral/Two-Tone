# Two-Tone HP Standard

**Status:** Draft v0.5  
**Scope:** HP, damage, healing, Overheal, Revive, and Vitality behavior

## 1. HP values and battle start

Every character and enemy has whole-number `current_hp` and `max_hp`. Maximum HP is derived from the unit’s stat allocation and must be greater than zero. Percentage inputs are whole numbers: `30` means 30%. Calculated HP amounts are rounded to the nearest whole number, with `.5` rounded up.

At the start of every battle:

```text
current_hp = max_hp
```

Current HP cannot fall below zero, but it may exceed max HP through Overheal or a Revive effect that restores more than max HP.

## 2. Damage and knockout

The damage mechanic calculates `final_damage`; HP applies it as follows:

```text
hp_lost = min(current_hp, final_damage)
new_current_hp = current_hp - hp_lost
```

Excess damage past zero is overkill and does not carry over to another target.

When current HP reaches zero:

- A character becomes **downed**. They cannot act or receive Heal or Overheal; only Revive can return them to active.
- An enemy is removed from the field and cannot be targeted or revived.

## 3. Heal

A Heal mechanic specifies `heal_percent`, such as `30` for 30% of max HP:

```text
heal_requested = round_nearest(max_hp × heal_percent ÷ 100)
heal_applied = min(heal_requested, max(0, max_hp - current_hp))
new_current_hp = current_hp + heal_applied
```

Ordinary Heal stops at max HP. Any unapplied portion is recorded and does not become Overheal automatically. Heal cannot target a downed ally.

## 4. Overheal

An Overheal mechanic specifies its own `overheal_percent`. Its percentage defines the effect’s total HP restoration, based on max HP:

```text
effect_amount = round_nearest(max_hp × overheal_percent ÷ 100)
heal_part = min(effect_amount, max(0, max_hp - current_hp))
overheal_part = effect_amount - heal_part
new_current_hp = current_hp + effect_amount
```

It fills missing HP first. Any surplus raises current HP above max HP. There is no global cap, so Overheal can accumulate.

For example, at 80/100 HP, a 30% Overheal restores 20 HP to max and adds the remaining 10 above max, ending at 110/100. At 100 HP or above, the full amount becomes Overheal.

A downed character cannot receive Overheal; they require Revive.

## 5. Revive

A Revive mechanic specifies `revive_percent`, based on max HP:

```text
revived_current_hp = round_nearest(max_hp × revive_percent ÷ 100)
```

Revive applies only to a downed ally. It sets current HP to this amount and returns the ally to active. If the amount exceeds max HP, the excess is recorded as Overheal. Revive is distinct from Heal.

## 6. Vitality

**Vitality** increases max HP by a percentage while preserving the unit’s current HP ratio:

```text
new_max_hp = round_nearest(old_max_hp × (100 + vitality_percent) ÷ 100)
new_current_hp = round_nearest(old_current_hp × new_max_hp ÷ old_max_hp)
```

For example, 70/100 HP becomes 140/200 HP after a 100% Vitality increase. Vitality is a stat change, not a Heal. A downed character remains at zero HP and stays downed.

Applying or removing Vitality should use the same ratio-preserving rule; confirming that removal behavior is intended remains open.

## 7. Event and tag requirements

HP mechanics use the Event and Tag Standard. They require:

- Events: `health.overheal`, `health.revive_restore`, `health.current_changed`, and `unit.removed`
- Tags: `effect.overheal` and `effect.vitality`
- Metric: `metric.overheal_added`

A Heal event records requested, applied, and unapplied HP. An Overheal event records the total amount and its portions applied to missing HP and above max HP. Enemy removal follows the knockout event. Revival records both HP restored and the unit’s return to active.

Vitality emits linked max-HP and current-HP change events. Its current-HP change is not counted as healing.

## 8. Remaining decisions

- Whether Vitality expiration and max-HP decreases use the same proportional adjustment as increases.
- Which units a specific Heal or Overheal mechanic may target; this is determined by each mechanic’s target rules.
