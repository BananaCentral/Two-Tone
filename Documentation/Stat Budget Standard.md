# Two-Tone Stat Budget Standard

## Character allocation

Each character has 600 allocation points distributed across six stats.
Each stat converts 100 points into its shared baseline.

| Stat | Baseline per 100 points |
|---|---:|
| HP | 80 |
| Attack | 20 |
| Critical Chance | 10% |
| Physical Defense | 5 |
| Magical Defense | 5 |
| Speed | 20 |

`Stat = round(baseline × allocated points / 100)`

Round combat values to the nearest whole number and Critical Chance to the
nearest 0.25 percentage points. Round halves upward. For example, 150 HP
points give 120 HP, and 50 Physical Defense points give 3 Physical Defense.

Character allocations total 600 before rounding. Rounded combat stats can
therefore imply a different total if converted back to allocation points.
Keep the original allocation for future balance changes.

## Rust implementation

`Character::stat_budget` stores each character's allocation in HP, Attack,
Physical Defense, Magical Defense, Speed, Critical Chance order.
`RuneStat::from_budget` applies the shared conversion. The Python reference
character stats in `balance_parameters.py` mirror the rounded results.

Enemy tier stats remain separately defined in the enemy specifications.
Rune bonuses use the shared baseline and are added after character conversion.
See the Rune System Standard for main and substat percentages.
