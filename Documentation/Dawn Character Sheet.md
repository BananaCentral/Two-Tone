# Dawn — Character Sheet

**Status:** v1.2

**Scope:** Dawn's base stats, Passive, Basic Attack, Skill, and Ultimate

## Character overview

Dawn is a resource-support ally who increases the team's Skill Point capacity and starting pool, buffs an ally's next Basic Attack, and uses her Ultimate to advance an ally and restore Skill Points.

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 50 | 50 |
| Attack | 30 | 150 |
| Physical Defense | 2 | 50 |
| Magical Defense | 6 | 150 |
| Speed | 20 | 100 |
| **Total** |  | **500** |

Dawn's allocations sum to 500 and follow the Stat Budget Standard.

## Passive — Trust Fund

**Mechanic ID:** `dawn.investment_passive`

The existing mechanic ID remains stable for benchmark and event compatibility.

Increases the ally team's starting Skill Points by 2 and maximum Skill Points by 2.

With the default resource values, this gives the team:

- 5 starting Skill Points (default 3 + 2)
- 7 maximum Skill Points (default 5 + 2)

## Basic Attack

**Mechanic ID:** `dawn.basic_attack`

Deals Magical damage to one enemy at a 1.0 multiplier. At Dawn's base Attack of 30, this is 30 damage before Magical Defense.

The Basic Attack restores 10 Ultimate energy and grants 1 shared Skill Point by default. Apply energy and Skill Point limits according to the Skills, Ultimates, and Stun Standard.

## Skill — Sponsor

**Mechanic ID:** `dawn.sponsor`

Grants one ally 100% [Amplification](Phase%201%20Mechanics%20Standard.md#7-amplification) for their next Basic Attack. The effect is consumed by that attack.

When Sponsor grants the buff, Dawn gains 20 Ultimate energy and recovers 1 shared Skill Point. The default Skill cost is 1 Skill Point, so a successful Sponsor use has a net Skill Point cost of 0.

Amplification adds with other applicable Amplification sources and multiplies damage after additive damage increases. With no other Amplification, Sponsor doubles the damage after those increases. For example, 100 base damage with a 20% damage increase becomes 120, then Sponsor raises it to 240 before Defense.

## Ultimate — Investment

**Mechanic ID:** `dawn.investment_ultimate`

Investment requires 100 Ultimate energy. It applies 100% Action Advance to one ally, enables shared Skill Point overflow for two turns, and restores 3 shared Skill Points.

While overflow is active, all SP gains may exceed the maximum. For example, 7/7 becomes 10/7 after the Ultimate. Overflow lasts through the next two Dawn turns, including stunned turns. Recasting refreshes the duration. Existing excess SP is retained when overflow expires or its Dawn is downed. Further gains cannot increase SP above the maximum unless overflow is active again.

Both effects resolve before the advanced ally takes their turn, so the restored Skill Points are available for that turn. Apply Action Advance according to the Turn and Cycle Standard. Ultimate activation follows the Skills, Ultimates, and Stun Standard.

## Event and tag tracking

Register each mechanic under its listed `mechanic_id` and record resolved effects according to the Event and Tag Standard. Track overflow application, refresh, and expiration under `dawn.investment_ultimate.overflow`.
