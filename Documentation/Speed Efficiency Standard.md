# Speed Efficiency Standard

## Rules

Speed is a signed whole-number stat. Round calculated Speed to the nearest
whole number, with halves rounded away from zero. Clamp Speed to a minimum
of -10. The default Speed budget is 100 points, which converts to 20 Speed.

Each cycle has a fixed duration. Each unit independently gains action
progress at its Speed Efficiency per cycle.

```text
Speed Efficiency = 0.5 + max(-10, Speed) / 40
```

| Speed | Progress per cycle | Cycles per natural turn |
|---:|---:|---:|
| -10 | 25% | 4 |
| 0 | 50% | 2 |
| 10 | 75% | 1.333… |
| 20 | 100% | 1 |
| 28 | 120% | 0.833… |
| 30 | 125% | 0.8 |
| 40 | 150% | 0.667… |
| 60 | 200% | 0.5 |

Each +1 Speed adds 2.5 percentage points of progress per cycle.
Fractional progress carries forward. A turn consumes 100% progress.
Turns on an exact cycle boundary belong to the cycle ending there.

## Runes and modifiers

Speed's Rune baseline remains 20. A main stat grants +8 Speed and a substat
grants +4 Speed. Four Runes can grant at most +20 Speed because main stats
must be distinct.

Percentage Speed modifiers apply to the magnitude of the equipped Speed
stat and add together. This keeps a slow from increasing a negative stat.
For example, a 25% slow changes 20 Speed to 15, and -5 Speed to -6.
A percentage modifier on zero Speed has no effect. Apply rounding and the
-10 floor to the resulting stat. This convention preserves the existing
stat-based behavior for positive Speed and defines behavior for negative Speed.

Changing Speed preserves accumulated action progress. Action Advance and
Action Delay directly add or subtract progress. A 100% advance grants one
turn of progress.

## Implementation

Reborn uses exact timing with 40 internal rate units per cycle. A unit at
Speed S earns max(-10, S) + 20 rate units per cycle. The team's composition
has no effect on cycle length. The trace's rotation value reports progress
per cycle and its schema version is 2. The old cycle_value field is removed.

The Python legacy engine and historical parity fixtures retain their
previous timing rules. Reborn's historical parity test explicitly selects
those rules for that fixture. New timing tests cover the current rules.
