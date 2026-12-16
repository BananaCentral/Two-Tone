# Two-Tone Rune System Standard

**Status** — Approved design standard

## 1. Equipment

Each character can equip up to three Runes. Every Rune belongs to one Rune Set. Runes from the same set are interchangeable for set bonuses. A character may equip multiple Runes from the same set or mix sets.

Each Rune has one Main Stat and two Sub Stats. Players select the stats independently for each Rune.

## 2. Stat values

Rune bonuses use the Base Mechanics stat values. The Main Stat grants 50% of the listed value and each Sub Stat grants 25%.

| Stat | Base value | Main Stat | Sub Stat |
|---|---:|---:|---:|
| HP | 100 | +50 | +25 |
| Attack | 20 | +10 | +5 |
| Physical Defense | 4 | +2 | +1 |
| Magical Defense | 4 | +2 | +1 |
| Speed | 20 | +10 | +5 |

All three selected stats must be different within a Rune. A Main Stat cannot also be a Sub Stat, and the two Sub Stats cannot match. Different Runes may use the same stat selections.

## 3. Equipped base stats

Rune bonuses add directly to the character's base stats. Percentage-based combat mechanics use the equipped base stat.

```text
Equipped base stat = character base stat + sum of equipped Rune bonuses
```

For example, three Runes with Attack as Main and HP and Speed as Sub Stats grant +30 Attack, +75 HP and +15 Speed. A character with 20 base Attack therefore has 50 equipped base Attack. A 50% Attack Boost raises that to 75.

## 4. Rune Set abilities

Each set has its own special ability. Count matching Runes separately for each set and activate only the highest strength reached by that set.

| Matching Runes | Ability strength |
|---|---:|
| 1 | 25% |
| 2 | 50% |
| 3 | 100% |

| Equipped sets | Active abilities |
|---|---|
| A + A + A | A at 100% |
| A + A + B | A at 50%, B at 25% |
| A + B + C | A at 25%, B at 25%, C at 25% |
| A + A | A at 50% |
| A | A at 25% |

Every equipped Rune grants its full individual stat bonuses regardless of set configuration.

## 5. Ability scaling

Scale each numerical effect by the set's activated strength. Apply the [Value Standard](Value%20Standard.md) when a calculated value becomes a whole-number gameplay value.

These examples illustrate scaling and do not define actual Rune Sets.

| Effect | Full strength | 50% strength | 25% strength |
|---|---:|---:|---:|
| Starting Skill Points | +2 | +1 | +1 after rounding |
| Maximum Skill Points | +2 | +1 | +1 after rounding |
| Action Advance | 50% | 25% | 13% after rounding |
| Attack Boost | 40% | 20% | 10% |
| Fortified | 20% | 10% | 5% |

Each set's ability definition must specify how its effects work at each strength, including any triggers, duration, limits or effects that cannot simply be scaled. Whole-number rounding can make different strengths produce the same result for small integer effects.

## 6. Stat value budget

Each Main Stat contributes 50 stat value and each Sub Stat contributes 25.

| Component | Stat value |
|---|---:|
| Main Stat | 50 |
| Sub Stat 1 | 25 |
| Sub Stat 2 | 25 |
| One Rune | 100 |
| Three Runes | 300 |
| Character base budget | 500 |
| Fully equipped budget | 800 |

Set abilities do not change the Rune's stat value budget. Their effects are tracked separately during combat.

## 7. Implementation scope

The simulator's [runes.py](../runes.py) validates equipment, adds stat bonuses and calculates active set strengths. Individual Rune Set abilities remain to be designed and integrated into combat. Combat effects should use the [Event and Tag Standard](Event%20and%20Tag%20Standard.md) for source and effect tracking.

## 8. Stat-only benchmark

Run `python rune_benchmark.py` to compare legal three-Rune stat builds against the expanded Phase 1 roster. The benchmark uses 100 paired seeds per profile and excludes set effects until those abilities are defined. See [rune-stat-benchmark.json](../Reports/rune-stat-benchmark.json) for the initial results.
