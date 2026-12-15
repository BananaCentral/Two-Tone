# Two-Tone Targeting and Damage Multiplier Standard

**Status:** Draft v0.2  
**Scope:** Target shapes, damage multiplier budgets, and multi-target damage distribution

## 1. Target side and shape

Each damaging ability targets one side: allies or enemies. Every target must be eligible under the ability and HP rules.

- **Single:** targets one eligible unit on the selected side.
- **Blast:** targets a primary unit and its immediate neighbors in that side’s ordered formation. An edge target can hit two units; an interior target can hit three.
- **AoE:** targets every eligible unit on the selected side.

Blast requires an ordered formation. Adjacent units are the positions immediately before and after the primary target; it does not jump over an empty or ineligible position.

## 2. Base damage multiplier budgets

| Ability | Single | Blast | AoE |
|---|---:|---:|---:|
| Passive | **0.5** | **0.5** | **0.5** |
| Basic Attack | 1.0 | 0.75 | 0.5 |
| Skill | 1.5 | 1.25 | 1.0 |
| Ultimate | 2.0 | 1.75 | 1.5 |

The table supplies the base multiplier budget for damaging abilities. An ability’s multiplier is applied to the user’s Attack stat. The table does not establish a shared character-wide pool for reallocating multipliers between abilities.

Multiplier budgets apply to damage only. Healing, Revive, Overheal, and other effects use their own values.

## 3. Multiplier increments and storage

Multipliers use increments of 0.25. A value between increments rounds to the nearest quarter, with an exact halfway value rounding up.

To comply with the Value Standard, store the multiplier as an integer number of quarter-units:

| Display multiplier | Stored quarter-units |
|---:|---:|
| 0.5 | 2 |
| 0.75 | 3 |
| 1.0 | 4 |
| 1.25 | 5 |
| 1.5 | 6 |
| 1.75 | 7 |
| 2.0 | 8 |

## 4. Damage distribution

Each damaging ability declares a distribution mode:

- **Full:** every target receives the full amount calculated from the multiplier.
- **Distributed:** calculate one total amount from the multiplier and split it as evenly as possible among the actual targets. If whole-number division leaves a remainder, assign the extra points in formation order.

Single-target abilities always use full damage.

A damaging Passive has a fixed 0.5 multiplier budget. It deals full damage when it affects one target and distributed damage when it affects multiple targets.

## 5. Calculation order

1. Calculate the multiplier damage: `round_nearest(Attack × multiplier)`.
2. For distributed damage, split that whole-number total across the actual targets.
3. Apply the relevant defense separately to each target according to the Damage Type Standard.
4. Apply the target's additive Vulnerability percentage after Defense.
5. Cap HP loss at the target's current HP; record any excess as Overkill.

Source-derived effects such as Luna's Ricochet use their own source percentage and actual HP loss basis instead of an Attack multiplier.

Example: with 20 Attack, a Passive has a 0.5 multiplier budget and creates 10 total damage. If it affects three targets in distributed mode, they receive 4, 3, and 3 damage before Defense.

## 6. Event and tag requirements

Every damaging ability declares:

- `ability_type`: `passive`, `basic_attack`, `skill`, or `ultimate`
- `target_side`: `ally` or `enemy`
- `target_shape`: `single`, `blast`, or `aoe`
- `damage_distribution`: `full` or `distributed`
- `multiplier_quarters`: integer number of quarter-units

A damage event records the multiplier and distribution used. Its tags include the relevant `target.*` shape tag and `distribution.*` tag.
