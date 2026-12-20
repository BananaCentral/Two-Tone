# Two-Tone Value Standard

**Status:** Approved v1.0  
**Scope:** Numeric values, percentages, stacking, and rounding across the simulator

## 1. Numeric values

HP, damage, healing, durations and counters use whole numbers. Percentages and ability multipliers use increments of 0.25. A percentage of 12.5 means 12.5%.

Turn-order ratios use exact integer numerator and denominator fields.

## 2. Rounding rule

Round whole-number gameplay values to the nearest integer. Round percentages and ability multipliers to the nearest 0.25 increment. Exact halfway values round away from zero.

| Calculated percentage | Stored percentage |
|---:|---:|
| 10.12% | 10% |
| 10.125% | 10.25% |
| 12.6% | 12.5% |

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
  round_to_quarter(base_source_percent × (100 + sum_of_source_modifiers) ÷ 100)
```

For example, a 100% increase to a 20% Vitality source makes that source 40%, not 120%.

If that 40% source is combined with a separate 10% source, the total is 50%. Multiple increases to one source do not compound in application order; their modifier percentages are added first.

## 5. Applying a combined percentage

After calculating and adding the effective sources, apply their combined percentage to the relevant base value. Round the resulting gameplay value using the rounding rule above.

For example, 30% Vitality applied to 100 max HP increases max HP by 30, giving 130 max HP.

## 6. Consistency with other standards

- Stat derivation uses whole-number rounding except for Critical Chance, which uses quarter-point precision.
- HP, Heal, Overheal, Revive, and Vitality calculations use this rounding rule.
- Event records store resolved values, including quarter-point percentages.
- Percentage-source stacking follows this standard even when the sources come from different units or mechanics.
- Damage multipliers use integer quarter-unit storage and the 0.25 increment rule.
- Turn-order ratios use exact integer numerator/denominator storage; their decimal displays are not stored values.
