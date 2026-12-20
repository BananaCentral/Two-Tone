# Aurora

## Base stats

| HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---:|---:|---:|---:|---:|---:|
| 100 | 20 | 0% | 5 | 5 | 30 |

## Passive — Cosmic Veil

Start battle with 3 Cosmic Veil stacks. Using Radiant Glow consumes one stack instead of a shared Skill Point while stacks remain. Prismatic Field restores the stack count to 3.

## Basic Attack

Deal full AoE mixed true damage with a 0.5 multiplier. Restore 10 Energy and 1 Skill Point.

The simulator interprets mixed true damage as half mixed damage and half true damage. Both halves use the same attack and multiplier.

## Skill — Radiant Glow

Apply one stack of Radiant Glow to every living enemy. Each stack deals 1% of the target’s current maximum HP as True damage at the start of its turn. Stacks cap at 10. Every application refreshes the duration to two target turns, including at maximum stacks. Restore 20 Energy.

When a marked enemy dies, half its stacks transfer to the next living enemy in formation order, wrapping to the beginning. Half stacks round to the nearest whole stack, with halves rounded up. Existing stacks combine up to the cap, and the longer remaining duration is retained. Each Aurora tracks her own stacks.

## Ultimate — Prismatic Field

Cost 120 Energy. Advance Aurora by 25% and create a field that increases the party’s Attack by 25% for three Aurora turns. Each attack by another ally advances Aurora by 25%, once per attack action. Aurora’s own attacks do not trigger this effect. Reusing the Ultimate refreshes the field. The field ends if Aurora is downed.
