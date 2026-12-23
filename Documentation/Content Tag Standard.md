# Two-Tone Content Tag Standard

## Purpose

Content tags describe the capabilities of a character, Rune set or enemy. They support roster searches, team suggestions and future build selection. They are separate from the event and mechanic tags used to record resolved combat.

## Rules

Use lowercase, dot-separated identifiers from the controlled catalog in [content_tags.py](../content_tags.py). Each profile has a stable ID, a content kind, classification tags and tags for each ability. The profile's searchable tags are the union of its classification and ability tags.

Add a catalog definition before introducing a tag. Attach tags to the ability that supplies the capability. Update the profile when the kit changes. Tags describe available capabilities, even when a specific battle does not trigger them.

| Family | Meaning | Example |
|---|---|---|
| `stat.*` | Allocatable stat | `stat.critical_chance` |
| `scaling.*` | Ability magnitude source | `scaling.max_hp` |
| `mechanic.*` | Combat eligibility or behavior | `mechanic.can_crit` |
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

Use `target.self` for effects that include the caster, including team Shields and self Vitality. `trigger.ally_attack` identifies follow-up or marked-target effects that benefit from allied attacks. Physical and Magical Shred use separate support tags so Mixed damage can benefit from both.

## Phase 1 examples

| Content | Selected tags |
|---|---|
| Aurora | `support.buffer`, `buff.attack`, `effect.dot`, `damage.mixed_true`, `trigger.ally_attack` |
| Dawn | `role.support`, `support.buffer`, `buff.basic_attack`, `effect.action_advance`, `resource.sp` |
| Soul | `role.dps`, `dps.basic_attack`, `dps.skill_point`, `dps.follow_up` |
| Dylan | `role.dps`, `dps.skill`, `dps.skill_point`, `dps.ultimate` |
| Luna | `role.dps`, `support.debuffer`, `dps.skill`, `effect.vulnerability` |
| Lily | `role.dps`, `role.sub_dps`, `buff.magical_attack`, `effect.magical_penetration`, `effect.magical_shred` |
| Tsunade | `role.dps`, `dps.skill_point`, `effect.stun`, `effect.physical_shred` |
| Logan | `role.sustain`, `role.tank`, `effect.shield`, `effect.siphon` |
| Dark Matter | `rune.ultimate`, `effect.action_delay`, `effect.dark_matter_immunity` |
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

Repeated tags require all tags to be present. Team suggestions enumerate distinct characters and rank teams by declared provider–recipient interactions, attack frequency and estimated shared SP pressure. Duplicate labels for the same interaction count once. They do not simulate battles or predict encounter difficulty or actual win rates. A team can satisfy multiple requirements through one member. Unknown tags fail validation.

The registry is available through `UnitSpec.content_tags`, `Rune.content_tags` and `get_profile(kind, id)`. Generic units and unregistered Rune IDs return an empty tag set. Use `find_content` for filtering and `suggest_teams` for suggestions. Combat win rates determine benchmark ratings.

## Benchmark formation selection

The unified benchmark selects up to seven distinct four-character teams per rated character using the same tag interactions as team suggestions. Every member must be connected to the team through at least one synergy path. Every pair does not need a direct match.

Teams rank by distinct directed interactions across all four members. Matching weakness coverage does not repeat the same provider effect. Attack triggers use base action frequency, and estimated SP pressure reduces the score. Stable character IDs break ties. A team must contain the rated character.

Providers are declared on individual abilities with eligible target tags. Self-only effects do not provide team synergy. The catalog validates rule IDs, tag names, provider scope and Rune activation metadata. Rune activation metadata records trigger, cooldown and required pieces. Rune bonuses and enemy threats are available as tags for future encounter-aware selection. The current team score uses character interactions only.

The benchmark uses the highest-ranked qualifying teams up to the configured cap. If fewer qualify, it uses the available ones. A character with no qualifying formation causes the benchmark to stop with an explanatory error.

Run `python content_tags.py teams --connected-only` to inspect qualifying teams and their links. Selection uses tags as a heuristic and does not predict win rates.

## Extending the catalog

Add new content to its registry with stable IDs and ability-level tags. Add new complementary pairs to `SYNERGIES` with the provider's eligible target tags. Declare provider tags only on abilities that actually benefit another ally or debuff enemies for the party. A rule contributes at most once per ordered character pair, even when multiple abilities supply it.

Active attacks also provide opportunities for `trigger.ally_attack` recipients such as Soul and Luna. Luna requires a marked enemy. Shred links match the damage type reduced by the affected Defense, including Mixed damage. These links indicate potential interactions and do not measure proc probability, uptime or damage.

For new Rune sets, add activation metadata to `RUNE_ACTIVATION` and implement the combat hook. Update the Rune cooldown consistency test when adding a set. Run `python -m unittest discover -q` to check the catalog and benchmark selection.

## Rune and enemy compatibility

The catalog includes Siphon as a party benefit. Each damaging ally can receive a Siphon match from Logan. Matches represent eligibility and do not guarantee healing when HP is full.

`rune_compatibility(character, set_ids)` checks active set strength and whether the wearer can supply the Rune's trigger. Aftermath requires a damaging Skill. Unity requires a Skill targeting another ally, including a team-targeting Skill. Eternal Sun triggers after a Skill. A single Rune does not activate a set.

`encounter_coverage(team, enemies, loadouts)` lists potential responses to tagged enemy threats. Responses can mitigate a threat without preventing it. Empty responses identify gaps, such as Stun and enemy healing. Rune and enemy coverage is informational and does not change the whole-team character synergy score.

The default benchmark uses seeds 0–24. The [Rune Synergy Standard](Rune%20Synergy%20Standard.md) describes kit-based stat allocation and seed rotations. Use `--seed-count 10` for a shorter preview.

## Stat and critical tags

The stat registry lists all six allocatable stats. Ability scaling tags distinguish the source's maximum or current HP from the target's maximum HP. `mechanic.can_crit` identifies abilities whose damage can roll Critical Chance. Fixed Reflect and Echo damage do not reroll critical hits.

Rune instances include tags for their three allocated stats. The Rune set catalog describes set effects independently of those allocations. Critical Chance applies to eligible damage generally. Team synergy rules require a specific provider effect before granting a critical-related team link.

Search the stat catalog with `python content_tags.py stat` and inspect critical-eligible characters with `python content_tags.py character --tag mechanic.can_crit`.

## Allocation metadata

Character ability tags in `CHARACTER_SCALING` identify source Attack, source HP, target HP and critical eligibility. The stat registry and Rune instance tags describe allocated stats. Rune and directed team stat affinities are defined in `rune_synergy.py`. Follow the [Rune Synergy Standard](Rune%20Synergy%20Standard.md) when adding content.

## Enemy and Rune responses

Enemies have base stats and intrinsic abilities. They cannot equip Runes. Enemy
Special Attacks use `action.special_attack` and do not spend party Skill Points.
Enemy stat tags identify available stats, including zero-valued stats.
Ability tags identify Attack scaling, critical eligibility, and effects such as
Bear's Bleed and Recoil. Tiger's Speed tag includes its permanent Swift ability.

`rune_enemy_synergies(rune, enemy)` lists conditional responses from player
Runes to enemy capabilities. Dark Matter can delay eligible enemies, and Thorns
can absorb attacks and reflect Shield absorption. Bleed can be absorbed by a
Shield without triggering attack Reflect. Other sets have no specific response
in this catalog. `encounter_coverage` includes only active, compatible sets on
the player team. These links do not change benchmark rankings or imply immunity.

`enemy_stat_affinities` in `rune_synergy.py` exposes intrinsic ability scaling
for inspection. It does not assign equipment to enemies.
