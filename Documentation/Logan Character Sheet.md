# Logan — Character Sheet

**Status:** Approved design  
**Scope:** Base stats, Blood Pact, Basic Attack, Blood Shield, and Blood Thirst

Logan supports the party through Siphon and Shields. Blood Thirst increases his maximum HP and directs enemy targeting toward him.

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 10 | 50 |
| Physical Defense | 4 | 100 |
| Magical Defense | 4 | 100 |
| Speed | 30 | 150 |
| **Total** | | **500** |

## Passive — Blood Pact

**Mechanic ID:** `logan.blood_pact`

All allies on the field, including Logan, permanently gain 20% Siphon on damage they deal. Resolve Siphon using actual HP lost, excluding overkill, under the Phase 1 Mechanics Standard.

## Basic Attack

**Mechanic ID:** `logan.basic_attack`

Deals full Blast Magical Damage at a 0.5× multiplier. Restores 10 energy and grants 1 shared Skill Point.

## Skill — Blood Shield

**Mechanic ID:** `logan.blood_shield`

Costs 1 Skill Point and drains 20% of Logan's maximum HP. Each ally, including Logan, receives a Shield equal to the HP actually spent. The full value is granted to each recipient.

At 100 maximum HP, Logan spends 20 HP and each ally gains 20 Shield. Drain must leave Logan above zero HP. If he cannot pay, the Skill cannot activate.

Shields stack and last until depleted by default.

## Ultimate — Blood Thirst

**Mechanic ID:** `logan.blood_thirst`

Costs 100 energy. Deals full AoE Magical Damage at a 1.25× multiplier.

After use, Logan gains one 5% Vitality stack, up to five stacks. Vitality percentages add together, reaching 25% at five stacks, and preserve his current HP ratio. All stacks share a two-turn duration. Gaining a stack refreshes the duration. At five stacks, using Blood Thirst refreshes the duration without adding a stack. All stacks expire together.

Blood Thirst applies 25% Taunt to every enemy on the field for three turns. Reapplying Blood Thirst refreshes Logan's existing Taunt duration on each affected enemy. It does not add another Taunt roll.

## Event and tag tracking

Record Siphon healing, Drain paid, Shields granted and absorbed, Vitality stack changes and expiration, and Taunt applications, refreshes and targeting rolls under the Event and Tag Standard. Link effects to their originating ability and source for HPI attribution.

## Implementation status

Logan's combat hooks and regression tests are implemented. Fixed-path HPI attribution credits healing, Shields and Taunt when they enable later observed damage. Raw defensive metrics are reported separately.
