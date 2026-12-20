# Two-Tone Stat Budget Standard

**Status:** Draft v0.1  
**Scope:** 600-point stat allocation for characters and Grunts; tier scaling for Elite and Boss enemies

## 1. Purpose

Characters use the same six base stats and a fixed **600-point stat budget**. Grunts use the baseline allocation of 100 points per stat. Elite and Boss enemies instead use the tier multipliers defined in the [Base Mechanics Standard](Base%20Mechanics%20Standard.md).

The 600 points are **allocation points**, not the sum of the resulting in-battle stat values. Each stat has its own scale.

## 2. Baseline values

The baseline profile allocates 100 budget points to each stat:

| Stat | Actual stat at 100 budget points |
|---|---:|
| HP | 100 |
| Attack | 20 |
| Physical Defense | 4 |
| Magical Defense | 4 |
| Speed | 20 |
| Critical Chance | 10% | 100 |
| **Total allocation** | **600** |

## 3. Allocation rule

Each character and Grunt definition must provide a nonnegative whole-number allocation for all six stats. The HP allocation must be at least 1; other stat allocations may be zero. The allocations must total exactly 600:

`HP budget + Attack budget + Physical Defense budget + Magical Defense budget + Speed budget + Critical Chance budget = 600`

The simulator derives each base stat using the Value Standard rounding rule:

`actual stat = round(baseline stat × allocated budget ÷ 100)`

Equivalent conversion rules:

| Stat | Derived base stat |
|---|---|
| HP | `round_nearest(100 × HP budget ÷ 100)` |
| Attack | `round_nearest(20 × Attack budget ÷ 100)` |
| Physical Defense | `round_nearest(4 × Physical Defense budget ÷ 100)` |
| Magical Defense | `round_nearest(4 × Magical Defense budget ÷ 100)` |
| Speed | `round_nearest(20 × Speed budget ÷ 100)` |
| Critical Chance | `round_to_quarter(10 × Critical Chance budget ÷ 100)` |

The allocation is stored in the character or Grunt definition. The simulator derives the base stats from it; designers should not enter a separate stat line that could disagree with the allocation. Elite and Boss definitions use the tier-scaled values in the Base Mechanics Standard.

## 4. Example allocation

A character could use this allocation:

| Stat | Budget allocation | Derived base stat |
|---|---:|---:|
| HP | 140 | 140 |
| Attack | 130 | 26 |
| Physical Defense | 80 | 3 |
| Magical Defense | 70 | 3 |
| Speed | 80 | 16 |
| Critical Chance | 100 | 10% |
| **Total** | **600** | — |

The budget totals 600 even though the resulting combat stats do not. Each stat retains its own baseline scale.

## 5. Unit definition shape

A unit definition stores the allocation, not manually calculated base stats:

```json
{
  "unit_id": "example_character",
  "stat_budget": {
    "hp": 140,
    "attack": 130,
    "physical_defense": 80,
    "magical_defense": 70,
    "speed": 80,
    "critical_chance": 100
  }
}
```

At initialization, the simulator validates character and Grunt allocations and derives their base stats from the baseline table. Elite and Boss stats are derived using their tier multipliers.

## 6. Standardization rules

- Apply the baseline values and conversion formula to characters and Grunts. Elite and Boss stats use their tier multipliers.
- For character and Grunt definitions, require all six allocation fields.
- For character and Grunt definitions, require every allocation to be a nonnegative integer.
- For character and Grunt definitions, require the HP allocation to be at least 1.
- For character and Grunt definitions, require the allocation sum to equal exactly 600.
- Store derived stats as whole numbers except Critical Chance, which rounds to the nearest 0.25 percentage points.
- Keep a character's or Grunt's original allocation unchanged during battle.
- Apply temporary buffs and debuffs as runtime modifiers to effective stats; they do not alter the original budget allocation.
- For characters, the 600-point budget defines baseline stats before temporary battle effects. Enemy tier multipliers are applied to the baseline profile as defined in the Base Mechanics Standard.

## 7. Validation behavior

The simulator must reject a character or Grunt definition if:

- a stat allocation is missing;
- an allocation is negative or not an integer; or
- the six allocations do not sum to 600.

Validation errors should identify the invalid field or the incorrect total.

## 8. Open balancing decision

This draft permits zero allocations for Attack, Physical Defense, Magical Defense, and Speed. HP allocation must be at least 1 so every unit has positive maximum health. Decide later whether other stats need minimum or maximum allocations.

## 9. Implementation sequence

1. Define the baseline-stat table as the single source of truth.
2. Implement allocation validation.
3. Implement base-stat derivation from the allocation.
4. Add character and Grunt definitions using this format.
5. Add any minimums or maximums only after they are agreed and documented.
