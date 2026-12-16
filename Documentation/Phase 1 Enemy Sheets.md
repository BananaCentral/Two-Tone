# Two-Tone Phase 1 Enemy Sheets

**Status:** Draft v0.1  
**Scope:** Phase 1 Grunt enemy stats, Basic Attacks, and Passives

All three Phase 1 enemies are Grunts. They use their listed 500-point stat allocations and have a Passive and a Basic Attack. A Grunt has no Special Attack or Ultimate Attack.

## Monkey

| Stat | Value | Stat budget |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 20 | 100 |
| Physical Defense | 4 | 100 |
| Magical Defense | 4 | 100 |
| Speed | 20 | 100 |
| **Total** | — | **500** |

**Passive — Banana Peel:** Every time Monkey attacks, it has a 20% chance to Stun the target for 1 turn. Resolve the chance after the attack's damage event. Stun duration counts down on the target's turns, following the Skills, Ultimates, and Stun Standard.

**Basic Attack:** Full single-target Mixed damage at a 1.0 multiplier.

## Goblin

| Stat | Value | Stat budget |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 30 | 150 |
| Physical Defense | 4 | 100 |
| Magical Defense | 2 | 50 |
| Speed | 20 | 100 |
| **Total** | — | **500** |

**Passive — Pursuit:** Every time Goblin attacks, it has a 20% chance to Action Advance itself by 100%. Resolve the chance after the attack's damage event. If the advance makes Goblin ready, its extra turn joins the action timeline immediately.

**Basic Attack:** Full single-target Physical damage at a 1.0 multiplier.

## Slime

| Stat | Value | Stat budget |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 20 | 100 |
| Physical Defense | 2 | 50 |
| Magical Defense | 8 | 200 |
| Speed | 10 | 50 |
| **Total** | — | **500** |

**Passive — Residue:** Every time Slime attacks, it applies a separate 20% Vulnerability source to the target for 2 target turns. Resolve the application after the attack's damage event, so it affects later attacks. Separate sources add together and expire independently under the Vulnerability Standard.

**Basic Attack:** Full single-target Magical damage at a 1.0 multiplier.

## Shared resolution rules

- Each Phase 1 Basic Attack is a single-target attack. Its multiplier is the Base Mechanics Basic Attack Single value, 1.0.
- Phase 1 Passives resolve after their attack damage event. A Passive does not trigger itself.
- Chance-based Passives use a battle-seeded integer roll from 1 through 100. A roll of 1 through 20 succeeds for these 20% effects.
- Grunts have only a Basic Attack available, so their 60/30/10 attack-category weights reduce to a 100% Basic Attack choice.
- Enemy attacks do not spend ally Skill Points or Ultimate energy, and do not grant enemy energy.
