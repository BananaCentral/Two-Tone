# Two-Tone Phase 1 Mechanics Standard

**Status** — Approved design standard  
**Scope** — Recoil, Attack Boost, Fortified, Bleed, Echo, Amplification, Siphon, Drain, Taunt, Shield, and Reflect

## 1. Shared rules

All percentages and resolved values are whole numbers. Round calculated values to the nearest whole number using the [Value Standard](Value%20Standard.md). Percentage sources stack additively where applicable.

Record each mechanic's source, target, percentage, and actual HP or stat change using the [Event and Tag Standard](Event%20and%20Tag%20Standard.md). Record duration or remaining stacks for lasting effects.

## 2. Recoil

Recoil belongs to the Toll category. It is neither a Mark nor a Debuff.

Recoil deals True Damage equal to the percentage specified by its source of the affected entity's maximum HP. Physical and Magical Defense do not reduce it.

```text
Recoil damage = round_nearest(maximum HP × recoil percent / 100)
```

An entity with 100 maximum HP receiving 10% Recoil takes 10 damage. Fortified applies to all damage types, including True Damage.

## 3. Attack Boost

Attack Boost is a Buff that increases Attack by a percentage of base Attack. Add percentages from all active sources before calculating the increase.

```text
Attack = round_nearest(base Attack × (100 + total boost percent) / 100)
```

With 20 base Attack, 20% Attack Boost gives 24 Attack. Adding a 30% source gives 30 Attack. A 100% boost gives 40 Attack.

## 4. Fortified

Fortified is a Buff that reduces incoming damage from Physical, Magical, Mixed, and True Damage. Add all active Fortified percentages, then cap the reduction at 50%.

```text
effective Fortified = min(50, sum of active Fortified percentages)
damage received = round_nearest(incoming damage × (100 - effective Fortified) / 100)
```

For 100 incoming damage, 20% Fortified reduces damage to 80. Sources of 20% and 15% reduce it to 65. Sources of 20% and 40% reduce it to 50 because of the cap.

## 5. Bleed

Bleed belongs to the Damage over Time (DoT) category. It deals True Damage and is neither a Mark nor a Debuff.

All DoTs activate at the start of the affected entity's turn. Bleed consumes one stack per turn and deals 2% of the affected entity's maximum HP per consumed stack. Bleed can stack up to 10 times unless a source states otherwise.

```text
Bleed damage per turn = round_nearest(maximum HP × 2 / 100)
```

An entity with 100 maximum HP and three Bleed stacks takes 2 damage on each of its next three turns, consuming one stack each turn. The total is 6 HP before any other applicable effects.

## 6. Echo

Echo captures a source-specified percentage of the actual HP lost from one attack across all its targets. Overkill is excluded. It distributes the resulting pool evenly among all living opponents of the Echo source, including original targets that remain alive.

```text
source HP lost = sum(actual HP lost from the original attack)
Echo pool = round_nearest(source HP lost × Echo percent / 100)
```

If an attack removes 100 HP from each of three enemies and Echo is 20%, the pool is 60. With three living enemies, each receives 20 True Damage.

True Damage ignores Physical and Magical Defense. Vulnerability and Fortified still apply to each recipient under the normal damage rules. The pool is calculated once before applying Echo damage.

For whole-number distribution, divide the pool evenly and assign remaining points in field formation order. For example, 20 across three enemies gives 7, 7, and 6. No Echo damage is applied if no opponents remain. Echo cannot capture another Echo or other reaction damage.

The source that grants Echo defines its trigger and percentage. No Phase 1 character is assigned Echo by default.

## 7. Amplification

Amplification increases damage after applicable additive damage-percentage increases have been combined. Multiple applicable Amplification sources add their percentages together. The combined Amplification is applied as a separate multiplier.

```text
damage after increases = base damage × (100 + sum of damage increases) / 100
damage after amplification = round_nearest(
    damage after increases × (100 + sum of Amplification) / 100)
```

For example, 100 base damage with a 20% damage increase and 50% Amplification becomes 180 damage. Adding another 25% Amplification gives 210 damage. The two Amplification sources total 75%.

A source defines which damage it amplifies and how long it applies. Record the applicable damage increases and Amplification sources separately in the event log. Use the [Value Standard](Value%20Standard.md) when a calculated result becomes a whole-number gameplay value.

## 8. Event tracking

| Mechanic | Category | Record |
|---|---|---|
| Recoil | Toll | Source, target, maximum HP, percentage, actual HP lost |
| Attack Boost | Buff | Source, target, percentage, base Attack, effective Attack, duration |
| Fortified | Buff | Source, target, percentage, combined capped reduction, damage prevented, duration |
| Bleed | DoT | Source, target, stack count before and after, maximum HP, tick damage |
| Echo | Damage mechanic | Source, original damage event IDs, combined actual HP loss, percentage, pool, recipient shares and actual HP lost |
| Amplification | Damage modifier | Source, affected damage, individual and combined percentages, damage before and after amplification |

Track separate sources and causal links in the event log. Record actual HP loss after applicable reductions and HP caps. Bleed ticks consume one stack even when rounding produces zero damage.

## 9. Implementation scope

The simulator implements Recoil, Attack Boost, Fortified, Bleed, Echo, and Amplification. Sponsor applies Amplification to the next Basic Attack. Effect durations for individual sources and the ordering of simultaneous start-of-turn effects remain to be specified where needed.

Echo is available through `Battle.apply_echo` or the optional `echo_percent` argument to the attack resolver. Its damage and upstream HP loss are linked in the event log. The source mechanic must explicitly invoke Echo.

## 10. Siphon

Siphon heals an entity based on the actual HP its attack removes across all targets. The source specifies the percentage. Exclude overkill and use HP lost after damage reduction. Resolve Siphon once per attack.

```text
Siphon healing = round_nearest(sum of actual HP lost × Siphon percent / 100)
```

For example, 100 HP lost with 20% Siphon restores 20 HP before normal Heal rules. Siphon cannot heal a downed entity.

Record the source, recipient, contributing damage events, percentage, calculated healing and actual HP restored in the event log.

## 11. Drain

Drain is a Toll that spends HP to activate an ability. The source specifies the percentage of the user's maximum HP to spend.

```text
Drain cost = round_nearest(maximum HP × Drain percent / 100)
```

An entity with 200 maximum HP pays 40 HP for a 20% Drain. Pay once per activation before the ability resolves. Drain is direct HP expenditure and bypasses defense and damage modifiers, including Fortified.

An ability cannot be activated if its Drain cost would reduce the user to zero HP or below. The failed activation pays no HP.

Record the source, user, maximum HP, percentage, calculated cost, actual HP paid and linked ability activation in the event log.

## 12. Taunt



Taunt is a Debuff that influences an enemy's target selection. Each source specifies its chance and duration.

When an enemy selects a target, check active Taunts in application order. Roll each source's chance independently. On the first success, select that Taunt's source as the primary target. If all rolls fail, use the enemy's normal targeting rules.

For example, a 25% Taunt followed by a 50% Taunt gives the first source a 25% chance, the second a 37.5% chance, and normal targeting a 37.5% chance.

- Blast changes the primary target on a successful Taunt. Adjacent targets are affected normally.
- AoE targeting is unaffected.
- Remove the Taunt if its source is removed from the field.
- Reapplication depends on the source's mechanic. It may refresh the existing Taunt or add another stack. Stacked Taunts retain their application order for targeting rolls.

Record the source, affected enemy, chance, duration, application order, reapplication behavior, targeting rolls and selected target for event tracking.

## 13. Shield

A Shield provides a pool of protection that absorbs incoming damage. By default it lasts until depleted. A source may specify a duration or different stacking behavior.

Shields add together by default. For example, an ally with 20 Shield who receives 15 more has 35 Shield. Track each source and its remaining amount and duration.

Record Shield granted, absorbed damage, remaining Shield and source. Detailed interaction and consumption order for multiple timed Shields remain to be specified when needed.

## 14. Implementation status

Siphon, Drain, Taunt, and default stacking Shields are implemented in combat. The event log records source effects and resolved damage and healing.

## 15. Reflect

Reflect returns a source-specified percentage of the final damage an entity receives from an attack to the attacker as True Damage. Count actual HP lost and Shield absorbed after damage reductions. Exclude overkill.

```text
Reflect damage = round_nearest((HP lost + Shield absorbed) × Reflect percent / 100)
```

At 50% Reflect, an attack that removes 60 Shield and 40 HP returns 50 True Damage. Reflect damage cannot trigger Reflect on its recipient. Normal Vulnerability, Fortified, and Shield rules apply to the returned damage.

The simulator tracks each timed Reflect source independently. Sources resolve in application order after the primary attack's damage, and expire at the end of the target's turns. An effect applied during the target's turn first ticks at the end of its next turn. No Phase 1 character receives Reflect by default.

Use `Battle.apply_reflect` to grant Reflect. Record the granting source, effect instance, incoming damage event, HP loss, Shield absorption, percentage and resulting True Damage for event tracking.

## 16. Critical Damage

Every entity has Critical Chance, with a baseline of 10%. When an original attack damage instance resolves, roll independently for each target with positive pre-defense damage. A successful roll ignores 50% of the target's remaining Physical and Magical Defense for that hit, then multiplies damage by 1.5 after defense, Vulnerability and Fortified and before Shield absorption. Round to the nearest whole number. Critical Chance of 100% or more always succeeds. Critical defense ignore applies after defense reductions such as shred and penetration. It adds to direct defense ignore such as Bear's Sharp Claws, up to 100%.

Original damage-over-time ticks also roll for Critical Damage using their source's Critical Chance. Derived damage such as Reflect, Echo and Ricochet does not roll again. HP costs and recoil cannot critically hit.

A Rune can allocate Critical Chance as one of its three distinct stats. Each allocation grants 25% of the baseline stat value. Percentages, including Critical Chance, round to the nearest 0.25 percentage points. A Critical Chance allocation grants 2.5 percentage points. Damage events record whether the hit was critical and the multiplier.

## Targeting and shared damage

Single-target attacks apply the entire damage pool to one target. Blast hits the
selected target and adjacent living targets. AoE hits all living enemies. Both
split the damage pool evenly among the targets hit, assigning integer remainders
in formation order. Apply per-target defenses and critical hits after splitting.
Target-specific HP scaling uses each target's maximum HP before division by the
number of targets hit. Separate status applications and damage over time ticks
remain per target.

## Shared baseline ability multipliers

| Ability | Multiplier |
| --- | --- |
| Damaging passive | 0.5× |
| Basic | 1.0× |
| Single-target skill | 1.5× |
| Single-target ultimate | 2.0× |

Passive triggers and kit-specific overrides are defined by the character.
The generic reference unit has no automatic passive trigger.
