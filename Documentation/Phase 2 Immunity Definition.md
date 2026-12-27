# Phase 2 Immunity

Immunity prevents new debuffs from being applied to the protected entity, except for DoTs and crowd control. The source specifies the duration in target turns.

## Rules

- Immunity blocks harmful marks, defense shred and vulnerability.
- DoTs such as Corrosion, Radiant Glow and Bleed can still be applied, refreshed, transferred and tick normally.
- Crowd control can still be applied. This includes stun, taunt, slows and action delay.
- Existing debuffs remain until they expire or are cleansed. Immunity does not cleanse.
- Buffs, healing and action advances are unaffected.
- Reapplying Immunity keeps the longer remaining duration. A duration of zero does nothing.
- Duration decreases at the end of each subsequent target turn. The turn on which Immunity is granted does not consume a turn.

The generic combat ability `ImmunitySelf(turns)` grants Immunity to its user. Character and enemy sources can grant it to a specific target using the shared operation. No existing character or enemy is assigned Immunity by this definition.
