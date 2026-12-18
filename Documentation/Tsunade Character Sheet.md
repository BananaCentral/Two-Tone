# Tsunade

## Base stats

| HP | Attack | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|
| 150 | 30 | 4 | 2 | 10 |

## Passive — Slow Start

After each Basic Attack, Skill or Ultimate, roll once. A 75% chance grants one stack and a 25% chance removes one stack. Stacks range from zero to five. Each stack increases base Speed by 50%, additively. Without Rune stats, Speed ranges from 10 to 35.

## Basic Attack

Full single-target Physical damage, 1.0×. Has a 25% chance to Stun the target for one turn. Restores 10 Energy and 1 SP.

## Skill — Body Slam

Full Blast Physical damage, 1.25×. Roll once per attack. On success, all surviving targets receive 25% Physical Shred for two target turns. Costs 1 SP and restores 20 Energy.

## Ultimate — Thrash

Full AoE Physical damage, 1.5×. Costs 100 Energy. After dealing damage, has a 25% chance to increase Tsunade's Attack by 25% for two Tsunade turns.

## Implementation assumptions

Slow Start begins at zero stacks. Its roll occurs after the action resolves, including Ultimates used outside Tsunade's turn. Stun does not refresh an existing Stun. Thrash's Attack boosts stack additively with independent durations. They expire at the end of Tsunade's second subsequent turn, and the turn in which she applies one does not consume its duration. Stunned turns count. Random rolls use a separate seeded stream.

Tsunade is registered as a DPS with Basic Attack, Skill Point and Ultimate damage tags. Her ability tags also include Speed Boost, Stun, Physical Shred and Attack Boost. The unified benchmark compares eligible full and mixed Rune sets. Its standard comparison loadout uses Aftermath.

Stun and Physical Shred use the source-based HPI rules in the [HPI Rating Standard](Character%20Performance%20and%20HPI%20Rating%20Standard.md).
