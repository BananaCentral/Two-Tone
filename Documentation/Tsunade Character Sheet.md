# Tsunade

## Base stats

| HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|---:|
| 112 | 28 | 10% | 7 | 3 | 4 |

## Passive — Momentum

At battle start, advance Tsunade's action by 25%. When she attacks with her Basic Attack, Skill or Ultimate, advance her action by 20% once per attack action. When an enemy attacks her, advance her action by 10% per attacking entity. Multiple hits from the same entity in one attack count once. Separate attack actions count separately.

## Basic Attack

Full single-target Physical damage, 0.75×. Has a 40% chance to Stun the target for one turn. Restores 10 Energy and 1 SP.

## Skill — Body Slam

Full Blast Physical damage, 1.0×. Has a 40% chance to apply 25% Physical Shred for two target turns, stacking up to twice. Costs 1 SP and restores 20 Energy.

## Ultimate — Thrash

Full AoE Physical damage, 1.25×. After dealing damage, has a 40% chance to increase Tsunade's Attack by 20% for two Tsunade turns, stacking up to twice. Costs 100 Energy.

## Implementation details

Body Slam rolls once per action and applies the result to all surviving targets. Shred and Attack boost stacks have independent durations until a successful application at maximum stacks refreshes all stacks of that effect to two turns. Shred refreshes only on the affected target and for the same Tsunade. Attack boosts applied during Tsunade's turn begin counting down on her subsequent turns. Stunned turns count. Stun does not refresh an existing Stun.

Tsunade is registered as a DPS with Basic Attack, Skill Point and Ultimate damage tags. Her ability tags also include Action Advance, Stun, Physical Shred and Attack Boost.
