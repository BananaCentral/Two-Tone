# Phase 2 Immunity

Immunity prevents new debuffs from being applied to the protected entity. The source specifies the duration in target turns. A source may grant Immunity to itself or to another entity through the shared grant operation.

## Rules

- Immunity blocks new DoTs, harmful marks, defense shred, vulnerability, slows, stuns, taunt and action delay.
- Existing debuffs remain and continue to tick. Cleanse removes existing debuffs separately.
- Buffs, healing and action advances are unaffected.
- Reapplying Immunity keeps the longer remaining duration. A duration of zero does nothing.
- Duration decreases at the end of each subsequent target turn. The turn on which Immunity is granted does not consume a turn.
- DoT transfers to an immune target are blocked. Screening does not bypass Immunity.

The generic combat ability `ImmunitySelf(turns)` grants Immunity to its user. Character and enemy sources can grant it to a specific target using the shared operation. No existing character or enemy is assigned Immunity by this definition.
