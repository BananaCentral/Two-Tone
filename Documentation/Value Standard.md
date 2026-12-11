# Two-Tone Value Standard

**Status:** Approved v1.0  
**Scope:** Numeric values, percentages, stacking, and rounding across the simulator

## 1. Whole-number rule

All stored, resolved, and event-recorded numeric values must be whole numbers. Ability multipliers are the exception in display format: they are stored as whole-number quarter-units and displayed in 0.25 increments. This includes:

- Stats and stat allocations
- Current and maximum HP
- Damage, healing, and Overheal amounts
- Durations and counters
- Percentages and percentage modifiers
- Ability multiplier quarter-units

A percentage is written as an integer: `10` means 10%.

Derived ratios, including Rotation Value and action progress, are stored as exact pairs of whole-number `numerator` and positive `denominator` fields. They may be displayed as decimals, but the stored ratio is not rounded. For example, `50 ÷ 100` is stored as `1/2` and may be displayed as `0.5`. Action progress may have a negative numerator when Action Delay creates a debt.

## 2. Rounding rule

When a calculation produces a fractional result, round to the nearest whole number. An exact `.5` rounds up.

Apply rounding when the result becomes a gameplay value, such as a derived stat, effective source percentage, or HP amount. Do not store or emit fractional values in unit state or event records. Ability multipliers instead round to the nearest 0.25 increment; an exact halfway value rounds up. Store a multiplier as its number of quarter-units: for example, 1.0 is 4 quarter-units and 0.75 is 3.

Examples:

| Calculated result | Stored value |
|---:|---:|
| 10.2 | 10 |
| 10.5 | 11 |
| 10.8 | 11 |

## 3. Additive percentage sources

Separate percentage sources that affect the same value are added together before being applied.

```text
20% source + 10% source = 30% total
```

For example, two Vitality sources of 20% and 10% produce 30% total Vitality.

## 4. Increasing an individual source

An effect that increases a percentage source changes that source’s magnitude relative to its original value. The percentage modifiers applied to the same source are added together before scaling it.

```text
effective_source_percent =
  round_nearest(base_source_percent × (100 + sum_of_source_modifiers) ÷ 100)
```

For example, a 100% increase to a 20% Vitality source makes that source 40%, not 120%.

If that 40% source is combined with a separate 10% source, the total is 50%. Multiple increases to one source do not compound in application order; their modifier percentages are added first.

## 5. Applying a combined percentage

After calculating and adding the effective sources, apply their combined whole-number percentage to the relevant base value. Round the resulting gameplay value using the rounding rule above.

For example, 30% Vitality applied to 100 max HP increases max HP by 30, giving 130 max HP.

## 6. Consistency with other standards

- Stat derivation from the 500-point budget uses this rounding rule.
- HP, Heal, Overheal, Revive, and Vitality calculations use this rounding rule.
- Event records store the whole-number values that were actually resolved.
- Percentage-source stacking follows this standard even when the sources come from different units or mechanics.
- Damage multipliers use integer quarter-unit storage and the 0.25 increment rule.
- Turn-order ratios use exact integer numerator/denominator storage; their decimal displays are not stored values.
