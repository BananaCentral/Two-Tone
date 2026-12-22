# Two-Tone Phase 1 Enemy Sheets

**Status** — Approved roster  
**Scope** — Grunts, Elites and Bosses

These are base stats. Tiger's Swift increases its combat Speed from 48 to 72.

## Stats

| Enemy | Tier | HP | Attack | Critical Chance | Physical Defense | Magical Defense | Speed |
|---|---|---:|---:|---:|---:|---:|---:|
| Monkey | Grunt | 64 | 16 | 16% | 3 | 3 | 32 |
| Goblin | Grunt | 80 | 28 | 10% | 5 | 3 | 20 |
| Slime | Grunt | 144 | 16 | 0% | 4 | 11 | 8 |
| Tiger | Elite | 128 | 48 | 36% | 4 | 4 | 48 |
| Unicorn | Elite | 192 | 32 | 0% | 10 | 14 | 64 |
| Bear | Boss | 384 | 60 | 48% | 6 | 6 | 60 |

## Grunts

### Monkey

**Banana Peel** — After each attack, a 15% chance to Stun the target for one turn.

**Basic Attack** — Full single-target Mixed damage, 1.0×.

### Goblin

**Pursuit** — After each attack, a 20% chance to Action Advance itself by 25%.

**Basic Attack** — Full single-target Physical damage, 1.0×.

### Slime

**Residue** — After each attack, apply a separate 25% Vulnerability source for two target turns.

**Basic Attack** — Full single-target Magical damage, 1.0×.

## Elites

### Tiger

**Swift** — Permanent 50% Speed Boost.

**Basic Attack** — Full Blast Physical damage, 0.75×.

**Special Attack** — Full Blast Physical damage, 1.0×. After dealing damage, gain a permanent 10% Attack Boost, stacking up to five times. Each stack uses base Attack. Maximum Attack is 72.

### Unicorn

**Force Field** — Permanent 25% Fortified.

**Basic Attack** — Full Blast Magical damage, 0.75×.

**Special Attack** — Full Blast Magical damage, 1.0×. Heal for 20% of the total actual HP lost across all targets. Overkill does not count. Healing is capped at maximum HP.

## Boss

### Bear

**Sharp Claws** — Ignore 25% of the target's Physical and Magical Defense.

**Basic Attack** — Full single-target Physical damage, 1.0×.

**Special Attack** — Full Blast Physical damage, 1.0×. Apply one Bleed stack for two target turns to each surviving target, up to two stacks per target. At the cap, refresh the oldest stack. Each active stack deals 2% of maximum HP at the start of each target turn.

**Ultimate Attack** — Full AoE Physical damage, 1.75×. After dealing damage, Bear takes 10% maximum HP as Recoil, before applicable modifiers.

## Resolution

Enemy action category weights are 60 Basic, 30 Special and 10 Ultimate, restricted to the categories available to the tier. Enemies spend no Skill Points or Energy. Single targets are selected uniformly among living allies. Blast chooses a center reaching the most living allies, with seeded random ties. AoE targets all living allies.

See the [Phase 1 Mechanics Standard](Phase%201%20Mechanics%20Standard.md) for Bleed, Recoil, Attack Boost and Fortified. Bear's Bleed duration and stack limit take precedence over the general Bleed rules.
