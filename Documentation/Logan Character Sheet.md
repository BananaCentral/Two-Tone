# Logan — Character Sheet

**Status:** Approved design  
**Scope:** Base stats, Blood Pact, Basic Attack, Blood Shield, and Blood Thirst

Logan supports the party through Siphon and Shields, and applies Bleed with his attacks. Blood Thirst directs enemy targeting toward him.

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 128 | 160 |
| Attack | 12 | 60 |
| Physical Defense | 8 | 160 |
| Magical Defense | 8 | 160 |
| Speed | 12 | 60 |
| Critical Chance | 0% | 0 |
| **Total** | | **600** |

## Passive — Blood Pact

**Mechanic ID:** `logan.blood_pact`

All allies on the field, including Logan, permanently gain 10% Siphon on damage they deal. The effect persists after Logan is defeated. Resolve Siphon using actual HP lost, excluding overkill. Blood Thirst increases party Siphon to 15% for two recipient turns. Reapplying refreshes the duration.

Whenever Logan attacks, he applies one Bleed stack to each surviving target hit. Bleed is a DoT, and Immunity does not block it. See [Bleed](Bleed.md) for damage, timing, consumption, and the stack cap.

## Basic Attack

**Mechanic ID:** `logan.basic_attack`

Deals Blast Magical Damage at a 1.0× multiplier. Restores 10 energy and grants 1 shared Skill Point.

## Skill — Blood Shield

**Mechanic ID:** `logan.blood_shield`

Costs 1 Skill Point and drains 20% of Logan's maximum HP. Each ally, including Logan, receives a Shield equal to the HP actually spent. The full value is granted to each recipient.

At 128 maximum HP, Logan spends 26 HP and each ally gains 26 Shield. Drain must leave Logan above zero HP. If he cannot pay, the Skill cannot activate.

Shields stack and last until depleted by default.

## Ultimate — Blood Thirst

**Mechanic ID:** `logan.blood_thirst`

Costs 100 energy. Deals AoE Magical Damage at a 1.5× multiplier.

Blood Thirst applies 25% Taunt to every enemy on the field for two turns. Reapplying Blood Thirst refreshes Logan's existing Taunt duration on each affected enemy. It does not add another Taunt roll.

## Event and tag tracking

Record Siphon healing, Drain paid, Shields granted and absorbed, and Taunt applications, refreshes and targeting rolls under the Event and Tag Standard. Link effects to their originating ability and source in the event log.

## Implementation status

Logan's combat hooks and regression tests are implemented. The event log records healing, Shields, Bleed and Taunt.
