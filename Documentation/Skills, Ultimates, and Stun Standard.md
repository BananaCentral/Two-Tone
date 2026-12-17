# Two-Tone Skills, Ultimates, and Stun Standard

**Status:** Approved v1.0  
**Scope:** Shared Skill Points, ally Ultimate energy, and Stun turn loss

## 1. Skill Points

Skill Points (SP) are a team-shared ally resource. The ally team starts battle with 3 SP and has a maximum of 5 SP by default. Other mechanics may change the starting amount or the maximum.

- A Basic Attack grants 1 SP by default.
- A Skill costs 1 SP by default.
- A Skill can be used only when the team has at least the required SP.
- SP cannot exceed the current maximum unless a mechanic explicitly permits overflow.

Unless a mechanic states otherwise, gains that would raise SP above its maximum are limited to the maximum.

## 2. Ultimate energy

Each ally has an Ultimate with an individual energy requirement. The default requirement is 100 energy unless the character or a mechanic states otherwise.

Each ally starts battle with energy equal to 40% of that ally's Ultimate requirement. Calculate the starting amount using the Value Standard rounding rule.

By default, an ally cannot store energy above their Ultimate requirement. Energy gains that would exceed this limit are capped at the requirement. A mechanic may explicitly allow excess energy or set a different limit.

Default energy changes:

| Trigger | Energy change |
|---|---:|
| Basic Attack used | +10 |
| Skill used | +20 |
| Each hit received by an ally | +5 |

These values may be changed by the character or mechanic. Each distinct hit against an ally grants energy, including each hit of a multi-hit action. The energy is granted even if defense, a shield, or another effect prevents all HP loss.

## 3. Ultimate activation

An ally may activate their Ultimate at any time when both conditions are met:

- The ally has at least the Ultimate's required energy.
- The ally is not stunned or downed.

Ultimate activation does not consume the ally's normal turn. By default, activating an Ultimate spends energy equal to its requirement. Because the default energy limit equals that requirement, the ally returns to 0 energy after activation. If a mechanic explicitly allows energy above the requirement, it must define how that excess is handled when the Ultimate is activated.

## 4. Skills and energy timing

A Basic Attack grants its default SP and energy gains when it is used. A Skill spends its SP cost and grants its default energy gain when it is used. Character- or mechanic-specific values replace these defaults.

## 5. Stun

Stun is a debuff that prevents an entity from acting for the number of turns specified by the source. An entity cannot activate its Ultimate while stunned.

Stun duration counts down on the affected entity's turns, not the source's turns. Each turn the affected entity loses to Stun reduces the remaining Stun duration by 1. For example, a 1-turn Stun causes the entity to lose its next turn and then expires.

A stunned entity's turn still counts as that entity's turn for duration countdown. Stun does not change the entity's Speed or Rotation Value.

## 6. Event and tag tracking

All SP, Ultimate energy, and Stun changes must be recorded using the Event and Tag Standard.

Resource events record the resource name, amount gained or spent, and before-and-after values. Use `skill_points` for shared SP and `ultimate_energy` for an ally's energy. A hit that grants energy must link the resource event to the hit event that triggered it, even when the hit caused no HP loss.

Stun application, turn loss, duration countdown, and expiration must be traceable to the source mechanic and affected entity. Each Stun instance retains its source and target identity throughout its lifecycle.

## 7. Value handling

SP, energy, Ultimate requirements, and Stun durations are whole-number values. Percentage-based starting energy uses the Value Standard: calculate 40% of the Ultimate requirement, then round to the nearest whole number, with an exact .5 rounding up.

## 8. Default values summary

| Rule | Default |
|---|---:|
| Starting shared SP | 3 |
| Maximum shared SP | 5 |
| Basic Attack SP gain | 1 |
| Skill SP cost | 1 |
| Ultimate energy requirement | 100 |
| Starting Ultimate energy | 40% of requirement |
| Basic Attack energy gain | 10 |
| Skill energy gain | 20 |
| Energy gained per hit received by an ally | 5 |
| Maximum stored Ultimate energy | Ultimate requirement |
