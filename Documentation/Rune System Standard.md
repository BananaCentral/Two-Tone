# Two-Tone Rune System Standard

**Status** — Approved design standard

## 1. Equipment

Each character can equip up to four Runes. Every Rune belongs to one Rune Set. Runes from the same set are interchangeable for set bonuses. Mixed sets and multiple Runes from the same set are allowed.

Each Rune has three distinct stats of equal value. Different Runes may select the same stats.

## 2. Stat values

Each selected stat grants 25% of its Base Mechanics value.

| Stat | Base value | Bonus per Rune |
|---|---:|---:|
| HP | 100 | +25 |
| Attack | 20 | +5 |
| Physical Defense | 4 | +1 |
| Magical Defense | 4 | +1 |
| Speed | 20 | +5 |

## 3. Equipped base stats

Rune bonuses add directly to the character's base stats. Percentage-based combat mechanics use the equipped base stat.

```text
Equipped base stat = character base stat + sum of equipped Rune bonuses
```

Four Runes with HP, Attack and Speed grant +100 HP, +20 Attack and +20 Speed. A character with 20 base Attack has 40 equipped base Attack. A 50% Attack Boost raises it to 60.

## 4. Rune Set abilities

Each set has its own special ability. Two matching Runes activate it at 50% strength. Four matching Runes activate it at 100% strength. One matching Rune grants no ability. A four-piece set does not also grant its half-strength ability.

| Equipped sets | Active abilities |
|---|---|
| 4 A | A at 100% |
| 3 A + 1 B | A at 50% |
| 2 A + 2 B | A at 50%, B at 50% |
| 2 A + 1 B + 1 C | A at 50% |
| 1 A + 1 B + 1 C + 1 D | None |

The same thresholds apply with fewer than four equipped Runes. All equipped Runes grant their stat bonuses regardless of set configuration.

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

Each set's ability definition must specify how its effects work at both strengths, including triggers, duration, limits and effects that cannot simply be halved.

## 6. Stat value budget

Each selected stat contributes 25 stat value.

| Component | Stat value |
|---|---:|
| Stat 1 | 25 |
| Stat 2 | 25 |
| Stat 3 | 25 |
| One Rune | 75 |
| Four Runes | 300 |
| Character base budget | 500 |
| Fully equipped budget | 800 |

Set abilities do not change the Rune's stat value budget. Their effects are tracked separately during combat.

## 7. Implementation scope

[Rune equipment](../runes.py) validates stat choices, adds stat bonuses and calculates active set strengths. The abilities are defined in [Phase 1 Rune Sets](Phase%201%20Rune%20Sets.md). The combat hooks implement the draft timing rules; see [Phase 1 Rune Set Performance](Phase%201%20Rune%20Set%20Performance.md) for the test assumptions and results. Combat effects should use the [Event and Tag Standard](Event%20and%20Tag%20Standard.md) for source and effect tracking.

## 8. Stat-only benchmark

Run `python rune_benchmark.py` to compare four-Rune builds against the expanded Phase 1 roster. The default benchmark uses 25 paired seeds per profile and excludes set effects. Older reports used previous Rune stat rules and are historical. Use `python rune_set_benchmark.py` to test the implemented set effects separately. See [rune-four-stat-benchmark.json](../Reports/rune-four-stat-benchmark.json) for results. The earlier three-Rune benchmark is a historical comparison.
