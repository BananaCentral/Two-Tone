# Soul — Character Sheet

**Status:** Approved v1.0  
**Scope:** Soul's base stats, Passive, Basic Attack, Skill, and Ultimate

## Character overview

Soul is an ally whose Skill builds a damage increase for their next Basic Attack. Their Passive lets other allies' attacks trigger charged follow-up damage.

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 100 | 100 |
| Attack | 20 | 100 |
| Physical Defense | 4 | 100 |
| Magical Defense | 4 | 100 |
| Speed | 20 | 100 |
| **Total** |  | **500** |

Soul uses the baseline allocation for each stat and meets the 500-point Stat Budget Standard.

## Passive — Follow Up

**Mechanic ID:** `soul.follow_up`

Soul starts battle with 5 Follow Up charges. Each charge allows one Follow Up proc. When another ally attacks an enemy, Follow Up activates if Soul has at least one charge. Soul's own attacks do not trigger Follow Up.

- A multi-hit attack from one unique source triggers Follow Up only once.
- The Follow Up targets the enemy or enemies struck by the triggering ally attack.
- Each proc consumes one charge.
- Follow Up deals True damage at a 0.25 multiplier based on Soul's Attack.
- If one enemy is targeted, it takes full damage. If multiple enemies are targeted, the damage is distributed evenly according to the Targeting and Damage Multiplier Standard.
- Lethal Slash refills Follow Up charges after its damage resolves, up to the maximum of 5.

At Soul's base Attack of 20, one Follow Up has 5 total damage before any distribution across multiple targets.

## Basic Attack

**Mechanic ID:** `soul.basic_attack`

Soul deals True damage to one enemy at a base multiplier of 0.75. At base Attack, this is 15 damage before other modifiers.

The Basic Attack grants 10 Ultimate energy and 1 shared Skill Point by default. It also applies all pending energy from Enhance. Energy gains follow the Skills, Ultimates, and Stun Standard, including the default energy cap.

### Enhance thresholds

Enhance activations increase this Basic Attack's damage and can change its target shape. The Basic Attack retains its 0.75 base multiplier for every target shape. Enhanced multi-target attacks deal full damage to each target; their damage is not distributed.

| Enhance activations since the previous Basic Attack | Target shape | Damage multiplier per target |
|---:|---|---:|
| 0 | Single | 0.75 |
| 1 | Single | 1.50 |
| 2 | Single | 2.25 |
| 3–4 | Blast | 3.00–3.75 |
| 5 or more | AoE | 4.50 or greater |

Each activation adds 100% Basic Attack damage. Percentage increases stack additively under the Value Standard. If `n` is the number of Enhance activations since Soul's previous Basic Attack:

```text
effective_multiplier = 0.75 × (100 + 100 × n) ÷ 100
```

The damage multiplier is resolved using the Value Standard's rounding rules. Basic Attack damage is then calculated using the Damage Type Standard.

After Soul uses Basic Attack, its accumulated Enhance activations and the associated pending Enhance energy are cleared. Enhance used afterward begins building the next Basic Attack.

## Skill — Enhance

**Mechanic ID:** `soul.enhance`

Soul may activate Enhance only during their own turn. Each activation:

- Costs 1 shared Skill Point.
- Increases Soul's next Basic Attack damage by 100%.
- Adds 20 Ultimate energy to the pending Enhance energy payout.
- Does not consume Soul's turn.

Soul may activate Enhance repeatedly during the same turn while the ally team has enough Skill Points. There is no activation cap. The accumulated damage increase and pending energy reset when Soul uses Basic Attack.

## Ultimate — Lethal Slash

**Mechanic ID:** `soul.lethal_slash`

Lethal Slash requires 100 Ultimate energy. Soul may activate it at any time when they have the required energy and are not stunned or downed. Ultimate activation does not consume Soul's normal turn.

Lethal Slash deals True AoE damage with a 1.25 multiplier. It deals full damage to every enemy hit. At base Attack, this is 25 damage per enemy before other modifiers.

After Lethal Slash's damage resolves, Soul's Follow Up charges refill to 5. Soul's Ultimate attack does not trigger Follow Up.

## Event and tag tracking

Register each mechanic under its listed `mechanic_id` and record its resolved effects according to the Event and Tag Standard. For Follow Up, record the triggering ally attack as its cause, the charge spent, each enemy affected, and the damage distribution when more than one enemy is hit. For Enhance, record Skill Point spending, the accumulated Basic Attack damage increase, and pending energy granted when Basic Attack is used.
