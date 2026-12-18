# Two-Tone Penetration Standard

## Definition

Penetration ignores a portion of the target's original Defense for the attacking entity. General Penetration applies to both Physical and Magical Defense. Physical and Magical Penetration apply only to their respective Defense types.

Penetration is personal. It does not change the target's stored Defense or benefit other attackers.

## Calculation

Calculate Penetration and [Shred](Shred%20Standard.md) from original Defense independently. Round each reduction to the nearest whole number using the Value Standard.

```text
penetrated defense = shredded defense − round_nearest(original defense × penetration percent / 100)
```

With 20 Magical Defense, 25% Magical Shred leaves 15 Defense. A user with 25% Magical Penetration ignores 5 more Defense, leaving 10 for that user's Magical damage. Other attackers see 15.

General and type-specific Penetration add together for each relevant Defense type. Mixed damage averages the resulting Physical and Magical defenses. True damage bypasses Defense. Negative resulting Defense follows the normal damage formula.

## Implementation

Set `UnitSpec.penetration_percent`, `physical_penetration_percent` or `magical_penetration_percent` for permanent personal Penetration. Lily's Diminishing Light supplies 25% Magical Penetration. Damage replay preserves Penetration when evaluating the extra damage enabled by Shred.
