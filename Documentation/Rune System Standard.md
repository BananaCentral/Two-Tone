# Two-Tone Rune System Standard

**Status** — Approved design standard

## 1. Equipment

Each character can equip up to four Runes. Every Rune belongs to one Rune Set. Runes from the same set are interchangeable for set bonuses. Mixed sets and multiple Runes from the same set are allowed.

Each Rune has one main stat and three distinct substats. All four stats on a Rune must differ. Different Runes may select the same stats.

Main stats must be unique across a character's equipped Runes. A substat may
match another Rune's main or substat.

## 2. Stat values

Each main stat grants 40% of the shared baseline. Each substat grants 20%.
The baseline represents 100 character budget points for that stat.

| Stat | Baseline | Main | Sub |
|---|---:|---:|---:|
| HP | 80 | +32 | +16 |
| Attack | 20 | +8 | +4 |
| Physical Defense | 5 | +2 | +1 |
| Magical Defense | 5 | +2 | +1 |
| Speed | 20 | +8 | +4 |
| Critical Chance | 10% | +4 percentage points | +2 percentage points |

## 3. Equipped base stats

Rune bonuses add directly to the character's base stats. Percentage-based combat mechanics use the equipped base stat.

```text
Equipped base stat = character base stat + sum of equipped Rune bonuses
```

Four Runes can each include HP if only one has HP as its main. That gives
+32 HP from the main and +48 HP from the three substats, for +80 HP total.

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

Each Rune allocates 100% of a baseline across its four distinct stats.

| Component | Baseline percentage |
|---|---:|
| Main | 40% |
| Each of three subs | 20% |
| One Rune | 100% |
| Four Runes | 400% |

Character base allocations total 600 points. Each stat converts 100 points
to its own baseline. Rune set effects are tracked separately.

## 7. Implementation scope

[Rune equipment](../runes.py) validates stat choices, adds stat bonuses and calculates active set strengths. The abilities are defined in [Phase 1 Rune Sets](Phase%201%20Rune%20Sets.md). The combat hooks implement the draft timing rules; see [Phase 1 Rune Set Performance](Phase%201%20Rune%20Set%20Performance.md) for the test assumptions and results. Combat effects should use the [Event and Tag Standard](Event%20and%20Tag%20Standard.md) for source and effect tracking.

## 8. Stat-only benchmark

Run `python rune_benchmark.py` to compare four-Rune builds against the expanded Phase 1 roster. The default benchmark uses 25 paired seeds per profile and excludes set effects. Older reports used previous Rune stat rules and are historical. Use `python rune_set_benchmark.py` to test the implemented set effects separately. See [rune-four-stat-benchmark.json](../Reports/rune-four-stat-benchmark.json) for results. The earlier three-Rune benchmark is a historical comparison.
