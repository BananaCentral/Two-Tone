# Luna — Character Sheet

**Status:** Draft v0.1  
**Scope:** Luna's base stats, Passive, Basic Attack, Skill, and Ultimate

## Character overview

Luna is an AoE attacker who marks enemies with Ricochet, allowing allied attacks to spread a portion of their actual HP loss across all Ricochet-marked enemies. Her Skill also applies Exposed marks that grant Vulnerability.

## Base stats

| Stat | Value | Allocation |
|---|---:|---:|
| HP | 112 | 140 |
| Attack | 20 | 100 |
| Physical Defense | 3 | 60 |
| Magical Defense | 3 | 60 |
| Speed | 28 | 140 |
| Critical Chance | 10% | 100 |
| **Total** |  | **600** |

Allocations follow the Stat Budget Standard.

## Passive — Ricochet

**Mechanic ID:** `luna.ricochet`

When Luna attacks an enemy, that enemy receives a Ricochet mark for 2 of its own turns, if it does not already have one. Applying Ricochet again while it is present does not refresh its duration. The attack that applies a new Ricochet mark does not trigger that mark.

When Luna or another ally attacks at least one previously Ricochet-marked enemy, Ricochet activates once for that attack source. Multi-hit, Blast, and AoE attacks from one source cannot activate it multiple times. For each entity hit by the source attack, calculate 15% of the HP that entity actually lost after Defense, Vulnerability, and the HP cap. Round each contribution using the Value Standard, then add the contributions together. Every living Ricochet-marked enemy on the field, including enemies hit by the source attack, receives that resulting amount.

Ricochet damage uses the triggering attack's damage type and does not apply Defense a second time. Vulnerability on a Ricochet recipient still increases the damage it takes. Ricochet damage cannot trigger another Ricochet.

## Basic Attack

**Mechanic ID:** `luna.basic_attack`

Deals distributed AoE Mixed damage with a 0.75 multiplier. At Luna's base Attack of 20, this calculates 15 total damage before Defense, then splits it as evenly as possible among living enemies.

The Basic Attack restores 10 Ultimate energy and grants 1 shared Skill Point by default.

## Skill — Exposed

**Mechanic ID:** `luna.exposed`

Costs 1 shared Skill Point, restores 20 Ultimate energy, and deals distributed AoE Mixed damage with a 1.0 multiplier. At base Attack, this calculates 20 total damage before Defense.

After its damage resolves, Exposed applies an Exposed mark to each surviving enemy hit. Each mark stack lasts 2 of that enemy's turns and grants a separate 20% Vulnerability source. The Exposed mark is `effect.mark`; the Vulnerability it grants is a separate `effect.debuff`.

Exposed stacks up to 2 times. If below the limit, another use adds one stack with a fresh 2-turn duration; existing stacks keep their remaining duration. At 2 stacks, another use refreshes the duration of both stacks to 2 turns without adding a stack. Each stack's Vulnerability expires with its Exposed mark. The two 20% sources add to 40% total Vulnerability.

## Ultimate — Meteor Shower

**Mechanic ID:** `luna.meteor_shower`

Requires 100 Ultimate energy. Luna may activate it at any time when she is not stunned or downed. Activation refills its charges to 3, then immediately launches an automatic distributed AoE Mixed attack with a 0.5 multiplier. That launch consumes one charge.

At Luna's base Attack, each launch calculates 10 total damage before Defense and distributes it across living enemies. The remaining 2 charges launch automatically at the start of Luna's next 2 turns, one launch per turn, until no charges remain. These launches do not consume Luna's normal turns.

## Event and tag tracking

Record each Ricochet mark as a lasting `effect.mark`. Record its damage as a separate `luna.ricochet` reaction linked to the ally attack that triggered it. Store the source targets' actual HP loss and the 15% contribution for each target; do not count overkill as Ricochet basis.

Record each Exposed mark and its corresponding Vulnerability source as separate linked effects, with independent effect instance IDs and matching 2-turn lifecycles. Record the Vulnerability percentage used on every damage event.

Record Meteor Shower's charge refill, immediate charge spend, automatic launches, damage distribution, and causal link to the Ultimate activation.
