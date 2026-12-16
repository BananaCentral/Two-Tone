# Two-Tone Rune System Standard

**Status** — Approved design standard

## 1. Equipment

Each character can equip up to four Runes. Every Rune belongs to one Rune Set. Runes from the same set are interchangeable for set bonuses. A character may equip multiple Runes from the same set.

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

For example, four Runes with Attack as Main and HP and Speed as Sub Stats grant +40 Attack, +100 HP and +20 Speed. A character with 20 base Attack therefore has 60 equipped base Attack. A 50% Attack Boost raises that to 90.

## 4. Rune Set abilities

Each set has its own special ability. Two matching Runes activate the ability at 50% strength. Four matching Runes activate it at 100% strength. A four-piece set does not also grant its half-strength ability.

| Equipped sets | Active abilities |
|---|---|
| 4 A | A at 100% |
| 3 A + 1 B | A at 50% |
| 2 A + 2 B | A at 50%, B at 50% |
| 2 A + 1 B + 1 C | A at 50% |
| 1 A + 1 B + 1 C + 1 D | None |

The same matching thresholds apply when fewer than four Runes are equipped. Unmatched Runes still grant their stat bonuses.

## 5. Ability scaling

For a numerical effect, a half-strength ability grants half its full-strength value. Apply the [Value Standard](Value%20Standard.md) when a calculated value becomes a whole-number gameplay value.

These examples illustrate scaling and do not define actual Rune Sets.

| Effect | Full strength | Half strength |
|---|---:|---:|
| Starting Skill Points | +2 | +1 |
| Maximum Skill Points | +2 | +1 |
| Action Advance | 50% | 25% |
| Attack Boost | 40% | 20% |
| Fortified | 20% | 10% |

Each set's ability definition must specify how its effects work at both strengths, including any triggers, duration, limits or effects that cannot simply be halved.

## 6. Stat value budget

Each Main Stat contributes 50 stat value and each Sub Stat contributes 25.

| Component | Stat value |
|---|---:|
| Main Stat | 50 |
| Sub Stat 1 | 25 |
| Sub Stat 2 | 25 |
| One Rune | 100 |
| Four Runes | 400 |
| Character base budget | 500 |
| Fully equipped budget | 900 |

Set abilities do not change the Rune's stat value budget. Their effects are tracked separately during combat.

## 7. Implementation scope

This standard defines equipment, stat values and set activation. Individual Rune Set abilities and simulator integration remain separate work. Combat effects should use the [Event and Tag Standard](Event%20and%20Tag%20Standard.md) for source and effect tracking.
