# Two-Tone Rune System Standard

**Status** — Approved design standard

## 1. Equipment

Each character can equip up to four Runes. Every Rune belongs to one Rune Set. Runes from the same set are interchangeable for set bonuses. Mixed sets and multiple Runes from the same set are allowed.

Each Rune has one Main Stat and two Substats. The three stats on a Rune must be distinct. Different Runes may select the same stats.

## 2. Stat values

The Main Stat grants 50% of its Base Mechanics value. Each Substat grants 25%.

| Stat | Base value | Main Stat | Substat |
|---|---:|---:|---:|
| HP | 100 | +50 | +25 |
| Attack | 20 | +10 | +5 |
| Physical Defense | 4 | +2 | +1 |
| Magical Defense | 4 | +2 | +1 |
| Speed | 20 | +10 | +5 |

## 3. Equipped base stats

Rune bonuses add directly to the character's base stats. Percentage-based combat mechanics use the equipped base stat.

```text
Equipped base stat = character base stat + sum of equipped Rune bonuses
```

Four Runes with HP as the Main Stat and Attack and Speed as Substats grant +200 HP, +20 Attack and +20 Speed. A character with 20 base Attack has 40 equipped base Attack. A 50% Attack Boost raises it to 60.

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

The Main Stat contributes 50 stat value and each Substat contributes 25.

| Component | Stat value |
|---|---:|
| Main Stat | 50 |
| Substat 1 | 25 |
| Substat 2 | 25 |
| One Rune | 100 |
| Four Runes | 400 |
| Character base budget | 500 |
| Fully equipped budget | 900 |

Set abilities do not change the Rune's stat value budget. Their effects are tracked separately during combat.

## 7. Implementation scope

[Rune equipment](../runes.py) validates stat choices, adds stat bonuses and calculates active set strengths. The abilities are defined in [Phase 1 Rune Sets](Phase%201%20Rune%20Sets.md). The combat hooks implement the draft timing rules; see [Phase 1 Rune Set Performance](Phase%201%20Rune%20Set%20Performance.md) for the test assumptions and results. Combat effects should use the [Event and Tag Standard](Event%20and%20Tag%20Standard.md) for source and effect tracking.

## 8. Stat-only benchmark

Run `python rune_benchmark.py` to compare four-Rune builds against the expanded Phase 1 roster. The default benchmark uses 25 paired seeds per profile and excludes set effects. Older reports used the previous two-stat Rune system and are historical. Use `python rune_set_benchmark.py` to test the implemented set effects separately. See [rune-four-stat-benchmark.json](../Reports/rune-four-stat-benchmark.json) for results. The earlier three-Rune benchmark is a historical comparison.
