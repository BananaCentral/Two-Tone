# Two-Tone Phase 1 Rune Sets

**Status** — Draft with trigger and cooldown rulings recorded

## 1. Equipment and strength

The [Rune System Standard](Rune%20System%20Standard.md) defines four equipment slots, with three distinct 25% stats per Rune. Two matching Runes activate a set at 50% strength. Four matching Runes activate it at 100% strength. A single Rune grants no set ability.

The following values follow the existing half-strength rule. Cooldown lengths remain unchanged at both strengths in this draft.

| Set | 100% strength | 50% strength | Cooldown |
|---|---|---|---|
| Amplify | 20% next Basic Attack Amplification per Skill, up to 3 stacks | 10% per stack | 1 turn after landing |
| Recycle | Restore 2 shared Skill Points | Restore 1 | 2 turns |
| Aftermath | 50% Echo | 25% Echo | 1 turn |
| Unity | 25% Action Advance | 13% Action Advance | 2 turns |
| Dark Matter | 100% / 80% / 60% Action Delay on Ultimate | 50% / 40% / 30% Action Delay | 2 target turns of immunity |
| Eternal Sun | Restore 20 Energy after a Skill | Restore 10 Energy | 1 wearer turn |
| Thorns | 10% max HP Shield, 25% Shield damage Reflect | 5% Shield, 13% Reflect | 2 wearer turns for Shield grant |
| Sharpness | +50% relative Critical Chance, +50% relative Critical Damage | +25% Critical Chance, +25% Critical Damage | None |
| Armored Assault | Twice the sum of both Defenses plus converted Attack | 1.5 times the sum of both Defenses plus converted Attack | None |

Unity's half-strength value is 12.5% before rounding. The [Value Standard](Value%20Standard.md) rounds it to 13%.

## 2. Amplify

When the wearer uses a Skill, add 20% [Amplification](Phase%201%20Mechanics%20Standard.md#7-amplification) to the wearer's next Basic Attack, up to three stacks (60%). At half strength, each stack grants 10%, up to 30%. After the wearer lands a Basic Attack, all Amplify stacks are consumed and the Rune enters its one-turn cooldown. Skills used during cooldown do not add stacks.

The bonus applies to the next Basic Attack as a whole. The draft treats a landed attack as one activation even if it hits multiple targets.

## 3. Recycle

When the wearer uses a Skill, restore two shared Skill Points. Soul’s Enhance counts as a Skill and triggers Recycle when it is ready, even though Enhance does not consume a turn. After restoring Skill Points, Recycle enters its two-turn cooldown.

Restoration respects the party's maximum Skill Points. The draft assumes the cooldown starts only if at least one point is actually restored.

## 4. Aftermath

When the wearer attacks with a Skill, apply 50% [Echo](Phase%201%20Mechanics%20Standard.md#6-echo). After Echo is applied, Aftermath enters its one-turn cooldown.

Echo captures actual HP lost from the Skill across its targets, excludes overkill, and distributes the resulting pool among all living enemies as True Damage. A multi-hit Skill is treated as one source for this draft.

## 5. Unity

When the wearer targets another ally with a Skill, Action Advance all living allies, including the wearer, by 25%. Unity then enters its two-turn cooldown. Other allies using Skills do not activate the wearer’s Unity.

## 6. Dark Matter

When the wearer uses an Ultimate, Action Delay eligible living enemies based on the number of living enemies at resolution. One enemy receives 100% delay, two to three receive 80%, and four to five receive 60% at full strength. Half strength halves these values. Immune enemies count toward the threshold but receive no delay. Each affected entity gains immunity to Dark Matter for two turns. Immunity is shared across wearers and expires after the target completes two turns, including stunned turns. Other enemies remain eligible. The wearer has no additional cooldown. For formations above five, the simulator currently uses the 60% group rate.

## 7. Eternal Sun

After the wearer completes a Skill, Eternal Sun restores 20 Energy at full strength or 10 at half strength, then enters a one-turn cooldown. The effect triggers even if Energy is already capped. Ultimate costs and starting Energy are unchanged. Basic Attacks and Ultimates do not trigger Energy restoration. Soul's free Enhance counts as a Skill.

## 8. Cooldowns and timing

Each Rune Set can be activated only by its wearer unless the set explicitly states otherwise. Cooldowns count the wearer’s turns. The remaining timing details below are proposed for implementation.

- Each equipped set has its own cooldown on its wearer. Different wearers track their own copies.
- Dark Matter instead tracks immunity on each affected target across all wearers.
- Sets begin ready at battle start.
- Cooldowns count the wearer's turns. The draft proposes counting turns lost to Stun.
- A cooldown begins after its trigger resolves. The turn in which it activates does not consume a cooldown turn.
- A one-turn cooldown blocks the next full wearer turn and becomes ready afterward. A two-turn cooldown blocks the next two full wearer turns.
- Action Advance and Action Delay use the [Turn and Cycle Standard](Turn%20and%20Cycle%20Standard.md). They change progress by the specified fraction of one full turn.

## 9. Events

Record the set ID, wearer, triggering action, strength, effect amount, affected units, and cooldown before and after each activation or tick. Link effect events to the triggering action using the [Event and Tag Standard](Event%20and%20Tag%20Standard.md).

Track actual SP restored, HP damage from Echo, and progress changes from Action Advance or Action Delay. Preserve causal links to the Rune source.

## 10. Decisions before implementation

The wearer-only trigger rule, wearer-turn cooldowns, and Soul’s Enhance triggering Recycle are confirmed.

Remaining proposed details for review

- Confirm the exact cooldown boundary in section 7, including turns lost to Stun.
- Confirm whether an Aftermath activation with zero captured damage starts cooldown and whether Amplify is consumed by a Basic Attack that removes no HP.
- Confirm the 13% half-strength Unity rounding and the proposed unchanged cooldown lengths at half strength.

The combat hooks are implemented in [rune_combat.py](../rune_combat.py). The timing assumptions above are used by the [Phase 1 Rune Set benchmark](Phase%201%20Rune%20Set%20Performance.md) pending final approval.

## 11. Thorns

When the wearer uses a Basic Attack, grant a Shield equal to 10% of their maximum HP. The Shield grant then enters a two-wearer-turn cooldown. At half strength, grant 5% of maximum HP.

While the wearer has a Shield, Thorns reflects 25% of damage absorbed by the Shield as True Damage to the attacker. At half strength, Reflect is 13% after rounding 12.5%. Any Shield qualifies, including Shields granted by allies. Reflect remains active during the Shield grant's cooldown.

If an attack breaks the Shield and also damages HP, only the Shield absorption contributes to Thorns. For example, an attack that removes 20 Shield and 40 HP returns 5 True Damage at full strength. Reflected damage cannot trigger Reflect.

Shields follow the standard stacking and duration rules. Thorns has no separate Reflect cooldown. The simulator records Shield absorption and links the reflected damage to the incoming attack.

## 12. Sharpness

Sharpness permanently increases the wearer's equipped Critical Chance by 50% and
Critical Damage by 50% at full strength. At half strength the increases are
25% each. Both increases are relative to the existing value.

For example, 10% Critical Chance becomes 15% at full strength, and the normal
1.5× critical damage multiplier becomes 2.25×. At half strength these become
12.5% and 1.875×. Critical Chance is rounded to the nearest quarter percentage
point using the existing Critical Chance standard. Sharpness has no trigger or cooldown.

## 13. Armored Assault

Armored Assault changes the Attack value used for attack damage calculations.
The full-strength value is `2 × (Physical Defense + Magical Defense) + converted Attack`.
The base stat budget is 600 with Critical Chance included. Attack costs 5
budget points per stat point. Divide that budget value by 25
to convert it into damage Attack. Two Defenses of 5 and Attack of 10 therefore
give `2 × (5 + 5) + 50 / 25 = 22`.

The wearer’s actual stats remain unchanged. The calculation uses current
effective Attack and Defenses. At two-piece strength, the Defense multiplier
is 1.5 instead of 2. With the same example, `1.5 × (5 + 5) + 50 / 25 = 17`.
The Rune has no cooldown.

