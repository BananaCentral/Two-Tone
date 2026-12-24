# Corrosion Standard

Corrosion is a magical damage-over-time (DoT) debuff. At the start of the affected entity's turn, each stack deals 20% of its source's Attack as raw magical damage. For example, a source with 20 Attack deals 4 raw damage per stack.

## Stacks and sources

- Each target normally holds at most **10 stacks total**, shared across all sources. An allied Zero's active Filter raises the source's cap to 15. Screening doubles stacks applied to enemies of Zero while its field is active, subject to the cap.
- Each source owns its applied stacks. New applications add only as many stacks as the target has room for. Excess stacks are discarded without replacing existing stacks.
- Each source's stacks use that source's current Attack, Critical Chance and Critical Damage. The engine rolls one critical hit independently for each source's stack group at each tick.
- Magical Defense and the normal critical defense-ignore rules apply. Damage is resolved against shields and health using the existing damage pipeline.
- Stacks last for **two turns of the affected entity**. They deal damage at the start of each of those turns and expire after the second tick.
- Applying any additional Corrosion refreshes all stacks on that target to two turns, including stacks from other sources. At 10 stacks, an application refreshes the duration without adding or replacing stacks.
- Defeating a source does not remove its stacks. They continue until the target's Corrosion expires.

## Rust implementation

`Ability::Corrosion(stacks)` applies stacks to one random living enemy. This is a standalone ability available to generic unit specifications. Named Phase 2 kits can call the same application handler when their targeting and stack counts are defined. Corrosion ticks before the affected unit acts, including when stunned.

Detailed traces identify each source's status and magical tick separately. The shared cap and source attribution are covered by Rust tests.
