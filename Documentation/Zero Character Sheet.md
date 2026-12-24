# Zero

## Base stats

| HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|---:|
| 80 | 20 | 12% | 3 | 3 | 32 |

## Passive — Filter

While Zero is alive, Filter doubles the maximum stacks of DoTs from any source. Every DoT application to an entity by any source grants Zero one Filter stack, up to 10. Each Filter stack increases Zero's Attack by 2.5%. Applying a DoT at its cap refreshes it and grants Filter.

## Basic attack

Deals distributed AoE magical damage with a 0.25 multiplier. Applies one Corrosion stack per affected enemy. Restores 10 energy and one skill point.

## Skill — Mesh

Grants every living ally, including Zero, a shield equal to twice the sum of Zero's Physical Defense and Magical Defense. At base stats this is 12 shield per ally. Restores 20 energy.

While any Mesh shield remains on an ally, an attack that damages their shield applies one Corrosion stack to the attacker, even when another shield absorbs the hit. Other shields are consumed first for Mesh attribution. The hit that depletes Mesh can trigger the effect.

## Ultimate — Screening

Deals distributed AoE magical damage with a 1.25 multiplier and applies two Corrosion stacks per affected enemy. Requires 80 energy.

## Engine decisions

Mesh shields stack with other shields and last until depleted. Mesh uses base defense values. Filter is permanent for the battle. Corrosion retains source attribution and its two-target-turn refresh rule. Filter can raise the shared Corrosion cap to 20 and Radiant Glow's cap to 20 regardless of who applies the DoT.
