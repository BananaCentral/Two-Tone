# Bleed

Bleed is a damage-over-time (DoT) mechanic. It is neither a mark nor a debuff.

At the start of the affected entity's turn, each current Bleed stack deals physical damage equal to 2% of that entity's maximum health. After the tick, one stack is consumed. Bleed persists until its stacks are consumed or removed. It does not tick on the applier's turn.

For example, with 1,000 maximum health and three stacks, the next three turns have raw damage of 60, 40 and 20 respectively, assuming no new stacks or other changes. Physical defense and normal damage modifiers can change the damage actually received.

Bleed stacks up to ten times by default. Explicit stack-cap modifiers or source-specific rules can override that limit. Immunity does not block Bleed. Cleanse removes DoTs under the shared Cleanse rule.

Reborn currently uses Bleed on Bear's attack. The source's critical chance and the shared physical damage and critical-defense rules apply to its ticks.
