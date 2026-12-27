# Phase 2 Immunity

Immunity protects an entity from specified debuff effects for a duration set by the source, measured in target turns.

## Rules

- Immunity blocks defense shred, vulnerability, taunts, slows and action delay.
- Marks can still be applied, refreshed and used for damage. Any vulnerability or similar debuff effect linked to a mark is suppressed while Immunity is active.
- Existing shred and vulnerability are suppressed while immune. Their durations continue to run, and any remaining effect resumes when Immunity expires.
- DoTs such as Corrosion, Radiant Glow and Bleed can still be applied, refreshed, transferred and tick normally.
- Stun can still be applied. Buffs, healing and action advances are unaffected.
- Immunity does not cleanse existing statuses. Reapplying it keeps the longer remaining duration. A duration of zero does nothing.
- Duration decreases at the end of each subsequent target turn. The turn on which Immunity is granted does not consume a turn.

The generic combat ability `ImmunitySelf(turns)` grants Immunity to its user. Character and enemy sources can grant it to a specific target using the shared operation. No existing character or enemy is assigned Immunity by this definition.
