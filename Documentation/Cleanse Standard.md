# Cleanse Standard

## Definition

Cleanse removes all debuffs, damage-over-time effects (DoTs), and marks from the targeted entity unless the source explicitly states otherwise.

## Resolution

- Remove all stacks and remaining durations of eligible effects immediately.
- Remove harmful control effects such as Stun and Taunt, Speed slows, Defense Shred, Vulnerability, DoTs and marks.
- Preserve positive buffs, shields, current HP, energy, skill points and permanent passives.
- Cleanse affects only the specified target. It does not remove a field or prevent future applications.
- Cleansing an entity with no eligible effects has no effect.

## Rust implementation

The shared Cleanse handler clears Stun, negative Speed modifiers, Corrosion, Bleed, Radiant Glow, marks, Shred, Vulnerability and Taunt. Speed is recalculated while preserving action progress. Detailed traces record removed effects.

Zero's Mesh cleanses its chosen ally or Zero himself before applying its Speed buff. Individual skills can define exceptions when needed.
