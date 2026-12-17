# Two-Tone Content Tag Standard

## Purpose

Content tags describe the capabilities of a character, Rune set or enemy. They support roster searches, team suggestions and future build selection. They are separate from the event and mechanic tags used to record resolved combat.

## Rules

Use lowercase, dot-separated identifiers from the controlled catalog in [content_tags.py](../content_tags.py). Each profile has a stable ID, a content kind, classification tags and tags for each ability. The profile's searchable tags are the union of its classification and ability tags.

Add a catalog definition before introducing a tag. Attach tags to the ability that supplies the capability. Update the profile when the kit changes. Tags describe available capabilities, even when a specific battle does not trigger them.

| Family | Meaning | Example |
|---|---|---|
| `role.*` | Character combat role | `role.support` |
| `support.*` | Support specialization | `support.buffer` |
| `buff.*` | Ally buff specialization | `buff.basic_attack` |
| `dps.*` | Meaningful damage source or SP dependence | `dps.skill_point` |
| `effect.*` | Effect provided | `effect.shield` |
| `damage.*` | Direct damage type | `damage.magical` |
| `target.*` | Target shape or recipient | `target.ally` |
| `resource.*` | Resource affected | `resource.sp` |
| `tier.*` | Enemy tier | `tier.elite` |
| `rune.*` | Rune trigger or affected action | `rune.skill` |

A Skill Point DPS spends shared SP to increase damage, including when a Skill enhances a later Basic Attack. `dps.skill` specifically means the Skill deals damage. A character that only spends SP on support does not receive a DPS tag. `buff.basic_attack` means the character or set amplifies a Basic Attack. Self-only enhancement is recorded as `effect.amplification`.

## Phase 1 examples

| Content | Selected tags |
|---|---|
| Dawn | `role.support`, `support.buffer`, `buff.basic_attack`, `effect.action_advance`, `resource.sp` |
| Soul | `role.dps`, `dps.basic_attack`, `dps.skill_point`, `dps.follow_up` |
| Dylan | `role.dps`, `dps.skill`, `dps.skill_point`, `dps.ultimate` |
| Luna | `role.dps`, `support.debuffer`, `dps.skill`, `effect.vulnerability` |
| Logan | `role.sustain`, `role.tank`, `effect.shield`, `effect.siphon` |
| Dark Matter | `rune.ultimate`, `effect.action_delay` |
| Bear | `tier.boss`, `effect.dot`, `target.aoe` |

## Search and team suggestions

Run these commands from the repository root.

```sh
python content_tags.py catalog
python content_tags.py character --tag role.support
python content_tags.py rune --tag effect.action_delay
python content_tags.py enemy --tag tier.elite
python content_tags.py teams --size 4 --tag role.sustain --tag dps.basic_attack
```

Repeated tags require all tags to be present. Team suggestions enumerate distinct characters and rank teams by declared provider–recipient interactions. They do not simulate battles or account for encounter difficulty, SP balance, overlap or actual win rates. A team can satisfy multiple requirements through one member. Unknown tags fail validation.

The registry is available through `UnitSpec.content_tags`, `Rune.content_tags` and `get_profile(kind, id)`. Generic units and unregistered Rune IDs return an empty tag set. Use `find_content` for filtering and `suggest_teams` for suggestions. Combat behavior and benchmark scoring are unchanged.
