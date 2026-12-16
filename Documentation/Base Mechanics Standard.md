# Two-Tone Base Mechanics Standard

**Status:** Draft v0.1  
**Scope:** Universal baseline stats, damaging ability multipliers, and enemy tiers

## 1. Purpose

This document defines the shared Base Mechanics reference used to build units and evaluate character performance. Characters and Grunts use the baseline stat template. Elite and Boss enemy stats scale that template by their tier multiplier.

## 2. Baseline stat template

| Stat | Base value | Stat budget allocation |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 20 | 100 |
| Physical Defense | 4 | 100 |
| Magical Defense | 4 | 100 |
| Speed | 20 | 100 |
| **Total allocation** | — | **500** |

The 500-point budget is distributed across the five stats for character builds according to the [Stat Budget Standard](Stat%20Budget%20Standard.md). The baseline profile allocates 100 points to each stat.

## 3. Base damaging ability multipliers

| Ability type | Single | Blast | AoE |
|---|---:|---:|---:|
| Passive | 0.5 | 0.5 | 0.5 |
| Basic Attack | 1.0 | 0.75 | 0.5 |
| Skill | 1.5 | 1.25 | 1.0 |
| Ultimate | 2.0 | 1.75 | 1.5 |

For the Base Mechanics HPI quota, count one Passive budget contribution per turn taken by each reference character: `0.5 × Attack`. At baseline Attack 20, this is 10 face-value quota per turn. This is quota cadence, not an instruction to force every character's actual Passive to trigger each turn; actual passive effects follow their own conditions and are credited from recorded HP impact.

These are multiplier budgets for damage. For the Base Mechanics HPI quota, first average each ability category's Single, Blast, and AoE multipliers equally. The resulting shape-averaged quota multipliers are Passive 0.5, Basic Attack 0.75, Skill 1.25, and Ultimate 1.75. Calculate face value from Attack and the shape-averaged multiplier before Defense, Vulnerability, and HP caps. This scalar quota is independent of target count and damage distribution; actual HPI still uses each ability's real target shape and Full or Distributed mode. The quota calculation is damage-type-neutral, equivalent to True Damage for this calculation only; it does not change actual combat damage. Damage resolution follows the [Damage Type Standard](Damage%20Type%20Standard.md). Non-damaging effects use their own values.

## 4. Enemy tiers

The generic tier template scales the baseline stats by tier. Phase 1 enemies use the explicit stats in the [Phase 1 Enemy Sheets](Phase%201%20Enemy%20Sheets.md), which take precedence over this template.

| Enemy tier | Stat multiplier | HP | Attack | Physical Defense | Magical Defense | Speed | Ability set |
|---|---:|---:|---:|---:|---:|---:|---|
| Grunt | 1× | 100 | 20 | 4 | 4 | 20 | Passive, Basic Attack |
| Elite | 2× | 200 | 40 | 8 | 8 | 40 | Passive, Basic Attack, Special Attack |
| Boss | 3× | 300 | 60 | 12 | 12 | 60 | Passive, Basic Attack, Special Attack, Ultimate Attack |

Enemy tier scaling is applied to the baseline stat values. Elite and Boss scaling is an enemy tier rule; it does not represent a 500-point character stat-budget allocation.

Every enemy has a Passive and Basic Attack. Elites and Bosses also have a Special Attack. Bosses additionally have an Ultimate Attack.

## 5. Enemy ability equivalencies

- **Basic Attack** uses the Basic Attack ability category.
- **Special Attack** is the enemy equivalent of a Skill and uses the Skill multiplier budget for its target shape.
- **Ultimate Attack** is the enemy equivalent of an Ultimate and uses the Ultimate multiplier budget for its target shape.
- Enemy Special Attacks do not spend Skill Points.
- Enemy Ultimate Attacks do not require or spend Energy.

Enemy targeting and the specific effects of each enemy's abilities are defined by that enemy's kit. This standard defines the tier's available ability categories and their selection weights.

## 6. Enemy action selection weights

At each enemy action choice, select among its available attack categories using these integer weights:

| Attack category | Weight |
|---|---:|
| Basic Attack | 60 |
| Special Attack | 30 |
| Ultimate Attack | 10 |

Only categories the enemy tier actually has are eligible; exclude unavailable categories without changing the other weights. Draw an integer uniformly from 1 through the sum of eligible weights, then select the category whose cumulative weight interval contains the draw. This preserves the intended chance ratios without storing fractional percentages.

| Enemy tier | Eligible weight ratio (Basic : Special : Ultimate) | Total eligible weight |
|---|---|---:|
| Grunt | 60 : — : — | 60 |
| Elite | 60 : 30 : — (2 : 1) | 90 |
| Boss | 60 : 30 : 10 (6 : 3 : 1) | 100 |

The selected category is chance-based. A battle log should record the enemy, eligible categories and weights, selected category, and random seed or draw when available. This policy chooses the attack category only; it does not define target selection or a deterministic enemy strategy.

## 7. Enemy target selection

- **Single:** choose uniformly at random from eligible living allies. Use the battle's recorded random seed.
- **Blast with Full damage:** evaluate each eligible primary target and choose one whose Blast reaches the greatest number of eligible living allies. If multiple centers reach the same maximum number, choose uniformly at random among those centers using the battle's recorded random seed.
- **Blast with Distributed damage:** use the same maximum-target-count rule. The total damage is split among the targets after the center is selected.
- **AoE:** target every eligible living ally.

Blast adjacency follows the Targeting and Damage Multiplier Standard. Target selection is resolved before damage and other ability effects.

## 8. Rounding and event records

All stat values and resolved damage values are whole numbers and follow the [Value Standard](Value%20Standard.md). Enemy action selection should be recorded through the [Event and Tag Standard](Event%20and%20Tag%20Standard.md), including the selected ability category and its source weights.

## 9. Phase 1 enemy roster

Monkey, Goblin, and Slime are Grunts. Tiger and Unicorn are Elites. Bear is a Boss. The [Phase 1 Enemy Sheets](Phase%201%20Enemy%20Sheets.md) define their stats, abilities and tier-specific exceptions to generic stat scaling.

## 10. Rating benchmark use

The Base Mechanics profile is the reference for the HPI quota in the [Character Performance and HPI Rating Standard](Character%20Performance%20and%20HPI%20Rating%20Standard.md). Enemy tier stats and action-category probabilities are standardized here. The initial rating suite uses 5 Grunts, 2 Elites and 1 Grunt, and 1 Boss and 2 Grunts. The benchmark still needs to define enemy formations, Elite and Boss kits, ally team context, and the number of randomized trials and seeds.
