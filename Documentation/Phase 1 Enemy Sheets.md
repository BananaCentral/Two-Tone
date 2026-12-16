# Two-Tone Phase 1 Enemy Sheets

**Status** — Approved roster
**Scope** — Grunts, Elites and Bosses

These explicit enemy stats take precedence over generic tier scaling. Each enemy uses the ability categories for its tier.

## Stats

| Enemy | Tier | HP | Attack | Physical Defense | Magical Defense | Speed |
|---|---|---:|---:|---:|---:|---:|
| Monkey | Grunt | 100 | 20 | 4 | 4 | 20 |
| Goblin | Grunt | 100 | 30 | 4 | 2 | 20 |
| Slime | Grunt | 100 | 20 | 2 | 8 | 10 |
| Tiger | Elite | 200 | 60 | 6 | 6 | 40 |
| Unicorn | Elite | 150 | 30 | 6 | 10 | 60 |
| Bear | Boss | 450 | 75 | 9 | 9 | 45 |

## Grunts

### Monkey

**Banana Peel** — After each attack, a 15% chance to Stun the target for one turn.

**Basic Attack** — Full single-target Mixed damage, 1.0×.

### Goblin

**Pursuit** — After each attack, a 25% chance to Action Advance itself by 50%.

**Basic Attack** — Full single-target Physical damage, 1.0×.

### Slime

**Residue** — After each attack, apply a separate 20% Vulnerability source for two target turns.

**Basic Attack** — Full single-target Magical damage, 1.0×.

## Elites

### Tiger

**Swift** — Permanent 50% Speed Boost. Effective Speed is 60.

**Basic Attack** — Full Blast Physical damage, 0.75×.

**Special Attack** — Full Blast Physical damage, 1.0×. After dealing damage, grant Tiger a permanent 10% Attack Boost. Stack up to five times against base Attack. The next Special uses the new Attack value. Maximum Attack is 90.

### Unicorn

**Force Field** — Permanent 25% Fortified.

**Basic Attack** — Full Blast Magical damage, 0.75×.

**Special Attack** — Full Blast Magical damage, 1.0×. Heal for 20% of the total actual HP lost across all targets. Overkill does not count. Healing is capped at maximum HP.

## Boss

### Bear

**Sharp Claws** — Ignore 25% of the target's Physical and Magical Defense.

**Basic Attack** — Full single-target Physical damage, 1.0×.

**Special Attack** — Full Blast Physical damage, 1.0×. Apply one Bleed stack to each surviving target, up to two stacks per target.

**Ultimate Attack** — Full AoE Physical damage, 1.75×. After dealing damage, Bear takes 10% Recoil. At 450 maximum HP this is 45 damage before applicable modifiers.

## Resolution

Enemy action category weights are 60 Basic, 30 Special and 10 Ultimate, restricted to the categories available to the tier. Enemies spend no Skill Points or Energy. Single targets are selected uniformly among living allies. Blast chooses a center reaching the most living allies, with seeded random ties. AoE targets all living allies.

See the [Phase 1 Mechanics Standard](Phase%201%20Mechanics%20Standard.md) for Bleed, Recoil, Attack Boost and Fortified. Bleed damage type remains a design decision. The current implementation provisionally resolves Bleed as fixed True Damage, subject to Vulnerability and Fortified.
