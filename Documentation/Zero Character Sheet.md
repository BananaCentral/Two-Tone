# Zero

## Base stats

| HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|---:|
| 80 | 20 | 12% | 3 | 3 | 32 |

## Passive — Filter

Increases the maximum stacks of every DoT applied by Zero or his allies by 50% while Zero is alive. The increase applies to the DoT's normal stack cap. Round the resulting cap to the nearest whole stack, with halves rounded up. Multiple living Zeros on the same side do not multiply Filter.

Zero starts each battle with 80% of his Ultimate energy capacity. With an 80-energy Ultimate, he starts at 64 energy.

Filter also grants Zero and his entire party 25% Speed permanently from battle start. This Speed bonus remains after Zero is defeated and adds to other Speed modifiers before rounding.

## Basic attack

Deals distributed AoE magical damage with a 0.25 multiplier. Applies one Corrosion stack to each affected enemy. Restores 10 energy and one skill point.

## Skill — Mesh

Cleanses one living ally or Zero himself and increases the target’s Critical Chance stat by 50% for two target turns. For example, 12% Critical Chance becomes 18% before other modifiers. Restores 20 energy.

The engine uses the standard one-SP skill cost. The automatic action policy prioritizes allies with removable effects, then allies without Mesh’s Critical Chance buff, then allies with a nonzero Critical Chance and higher base Attack. The target's turns determine buff expiry.

## Ultimate — Screening

Deals distributed AoE magical damage with a 1.25 multiplier. Creates a field for two turns. While active, enemies of Zero receive twice the number of stacks from any DoT application, regardless of source. The normal stack cap still applies. Requires 80 energy.

The engine counts the field's duration on Zero's turns and removes it when he is defeated. Recasting refreshes the duration. Multiple Screening fields do not multiply one another.

## Interactions

Filter increases the stack cap; Screening increases the number of stacks applied. Corrosion, Radiant Glow and Bleed use the shared DoT rules. Transferring existing stacks is not a new application.
