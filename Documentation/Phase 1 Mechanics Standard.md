# Two-Tone Phase 1 Mechanics Standard

**Status** — Approved design standard  
**Scope** — Recoil, Attack Boost, Fortified, and Bleed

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

Bleed belongs to the Damage over Time (DoT) category. It is neither a Mark nor a Debuff.

All DoTs activate at the start of the affected entity's turn. Bleed consumes one stack per turn and deals 2% of the affected entity's maximum HP per consumed stack. Bleed can stack up to 10 times unless a source states otherwise.

```text
Bleed damage per turn = round_nearest(maximum HP × 2 / 100)
```

An entity with 100 maximum HP and three Bleed stacks takes 2 damage on each of its next three turns, consuming one stack each turn. The total is 6 HP before any other applicable effects.

## 6. Event tracking

| Mechanic | Category | Record |
|---|---|---|
| Recoil | Toll | Source, target, maximum HP, percentage, actual HP lost |
| Attack Boost | Buff | Source, target, percentage, base Attack, effective Attack, duration |
| Fortified | Buff | Source, target, percentage, combined capped reduction, damage prevented, duration |
| Bleed | DoT | Source, target, stack count before and after, maximum HP, tick damage |

Track separate sources and causal links so the [HPI rating standard](Character%20Performance%20and%20HPI%20Rating%20Standard.md) can attribute effects. Record actual HP loss after applicable reductions and HP caps. Bleed ticks consume one stack even when rounding produces zero damage.

## 7. Implementation scope

This document establishes design rules. The simulator implementation and tests for these mechanics are separate work. Bleed's damage type, effect durations for individual sources, and the ordering of simultaneous start-of-turn effects remain to be specified where needed.
