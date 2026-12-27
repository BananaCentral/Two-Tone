# Luna — Character Sheet

**Status:** Approved design

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 112 | 140 |
| Attack | 20 | 100 |
| Physical Defense | 3 | 60 |
| Magical Defense | 3 | 60 |
| Speed | 28 | 140 |
| Critical Chance | 10% | 100 |
| **Total** | | **600** |

## Passive — Ricochet

**Mechanic ID:** `luna.ricochet`

Luna's attacks mark surviving enemies with Ricochet for two target turns.
An existing mark does not refresh. The attack applying a new mark does not
trigger it.

When Luna or an ally attacks at least one previously marked enemy, each living
marked enemy receives 10% of the original HP damage from each target hit,
including the attacked enemies. Calculate each contribution from actual HP
lost, excluding overkill, and round it using the Value Standard. Ricochet
cannot trigger itself.

For example, if three enemies each lose 100 HP, each contributes
100 × 10% = 10 damage. Each living marked enemy receives 10 + 10 + 10 = 30
Ricochet damage before applicable recipient modifiers, including enemies hit
by the original attack.

## Basic Attack

**Mechanic ID:** `luna.basic_attack`

Deals AoE Mixed damage at 1.0×. Restores 10 Energy and grants 1 shared Skill Point.

## Skill — Exposed

**Mechanic ID:** `luna.exposed`

Costs 1 Skill Point, restores 20 Energy and deals AoE Mixed damage at 1.25×.
Each surviving enemy hit receives an Exposed mark for two target turns.
Each stack grants 12.5% Vulnerability, up to two stacks and 25% total.
At the cap, applying Exposed refreshes both stacks.

## Ultimate — Meteor Shower

**Mechanic ID:** `luna.meteor_shower`

Costs 100 Energy. Refills three charges and immediately launches an automatic
AoE Mixed attack at 1.0×, consuming one charge. At the start of each subsequent
Luna turn, launch one attack and consume one charge until none remain.

## Events

Track Ricochet marks, source HP loss, each 10% contribution, Exposed stacks
and their durations, and Meteor Shower charge changes and launches.
