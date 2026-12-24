# Zero

## Base stats

| HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|---:|
| 80 | 20 | 12% | 3 | 3 | 32 |

## Passive — Filter

While Zero is alive, Filter increases the maximum stacks of allied DoTs by 50%. Each time Zero applies a DoT to an entity, he gains one Filter stack. Each stack increases his Attack by 2%, up to 10 stacks.

## Basic attack

Deals distributed AoE magical damage with a 0.25 multiplier. Applies one Corrosion stack per affected enemy. Restores 10 energy and one skill point.

## Skill — Mesh

Deals distributed AoE magical damage with a 0.75 multiplier and marks all surviving enemies with Mesh. Marked entities receive double the stacks of any DoT applied to them. Mesh restores 20 energy.

The engine uses the standard one-SP skill cost and a two-target-turn mark duration, refreshed on reapplication. These values were unspecified in the kit.

## Ultimate — Screening

Deals distributed AoE magical damage with a 1.25 multiplier and applies two Corrosion stacks per affected enemy. Requires 80 energy.

## Engine decisions

Filter applies to the DoT source's team. Stack caps round to the nearest whole stack, with halves rounded up. Corrosion retains its source attribution and two-target-turn refresh rule.
