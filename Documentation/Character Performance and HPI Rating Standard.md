# Two-Tone Character Performance and HPI Rating Standard

**Status:** Draft v0.5  
**Scope:** Expected HPI quota, weighted test policies, and win-rate rating

## 1. Purpose

This standard defines a reproducible character rating from two sources:

1. HP Influence (HPI)
2. Win Rate

Base stats and ability multipliers define the HPI reference quota; they are not added again as a separate rating source.

## 2. Base Mechanics reference quota

The HPI quota is calculated from a four-member reference team of identical Base Mechanics profiles, not from the character being rated. Stat values, enemy tiers, and ability multiplier budgets are defined in the [Base Mechanics Standard](Base%20Mechanics%20Standard.md). For each test profile, record the reference team's mean face-value quota per member as Q; this is the per-character quota for comparisons across full-team compositions. Calculate quota before Defense, Vulnerability, and HP caps, without assigning a damage type. This is equivalent to True Damage only for quota calculation. Actual HPI uses HP actually removed after the ability's declared damage type, Defense, Vulnerability, and HP caps. For quota calculations, average the Single, Blast, and AoE multipliers equally within each ability category: Passive 0.5, Basic Attack 0.75, Skill 1.25, and Ultimate 1.75. Multiply Attack by that shape-averaged value before rounding. This quota scalar does not multiply by target count or depend on Full versus Distributed mode. Use the Value Standard for rounding. The Base Mechanics reference uses the same action profile, turn opportunities, and encounter conditions as the character being rated. Enemy action-category and target selection follow the Base Mechanics Standard; encounter composition, enemy kits, and target shapes are fixed by the benchmark configuration.

### Reference simulation implementation

[reference_quota.py](../reference_quota.py) runs the four identical reference members against each Phase 1 lineup. At each turn opportunity, all living, unstunned reference members check Ultimate availability and activation weight in formation order, including on enemy turns. Each started, non-stunned turn then contributes one Passive quota and chooses Basic or Skill if the battle is still active. An Ultimate that ends the battle before a turn starts earns no additional Passive quota. Reference Passive and other actions use their shape-averaged scalar as single-target True Damage to advance the battle timeline. Quota is the face value before HP caps, including overkill. This is a reference modeling choice and does not define a playable Passive or target shape.

The runner averages unrounded per-member totals within each profile, then averages the three profiles and rounds once for the published quota. The seed set is shared across profiles. Reference and rated runs should use matching encounters and seeds.

Run `python reference_quota.py --grunts monkey monkey monkey monkey monkey` from the repository root. Use `--seed-count` and `--start-seed` for development runs. The default is 25 seeds starting at 0.

## 3. Weighted test policies

Each test battle continues until it concludes. Basic and Skill weights determine the normal action choice; Ultimate has a separate activation chance when it is available.

| Test | Basic Attack weight | Skill weight | Ultimate activation weight |
|---|---:|---:|---:|
| Basic-focused | 75 | 25 | 25 |
| Skill-focused | 25 | 75 | 75 |
| Balanced | 50 | 50 | 50 |

The three tests have equal weight in the final averages.

For automated rating runs, choose each allied single-target attack's target using these weights:

| Target strategy | Weight |
|---|---:|
| Lowest current HP | 50 |
| Highest current HP | 30 |
| Random living enemy | 20 |

Draw uniformly from 1 through 100 and select by the cumulative weights. If the chosen HP strategy has multiple tied targets, choose uniformly among those ties using the battle seed. For Allied Blast attacks, the current runner selects a center that reaches the most living enemies and breaks ties with the seed. AoE attacks target every living enemy. Enemy target selection is defined separately in the [Base Mechanics Standard](Base%20Mechanics%20Standard.md).

Action weights apply at each legal action decision. When Soul selects Skill, roll once for the number of Enhances before the Basic Attack. The weights are 40 for 1, 30 for 3, 20 for 5, and 10 for 7. Only roll counts affordable with current SP. Keep each eligible count’s original weight and omit ineligible counts without transferring their weights. For example, at 3 SP, roll 1 versus 3 Enhances with weights 40 and 30 over a total of 70. Soul performs the selected count, then uses Basic. SP recovered during the sequence does not change the count. If Skill is unavailable, it is omitted from the action choice; if Basic is the only legal normal action, Basic is selected. At every turn opportunity, including enemy turns, check each living, unstunned ally in formation order. If its Ultimate is ready, roll once using the test's Ultimate activation weight. On success, activate it immediately. Refresh turn readiness after all checks because an Ultimate can delay or defeat a ready unit. A failed roll may be retried at the next turn opportunity. The active ally then chooses its normal Basic or Skill. Enemy categories retain their existing enemy-turn policy because enemies do not use Energy. The Phase 1 default uses 25 paired seeds per profile.

## 4. HPI quota and HPI score

For each test profile, run the Base Mechanics reference team and record its mean per-member face-value quota:

- `Q1`: Base Mechanics face-value quota in the Basic-focused test
- `Q2`: Base Mechanics face-value quota in the Skill-focused test
- `Q3`: Base Mechanics face-value quota in the Balanced test

The quota is the arithmetic mean:

```text
HPI_quota = round_nearest((Q1 + Q2 + Q3) / 3)
```

Run the character being rated under the same three tests and encounter conditions. Let `A1`, `A2`, and `A3` be its attributed HPI results:

```text
Actual_HPI = round_nearest((A1 + A2 + A3) / 3)
HPI_score = round_nearest(min(100, 50 × Actual_HPI / HPI_quota))
```

Meeting the Base Mechanics quota scores 50. Half the quota scores 25; 1.5 times the quota scores 75. A score is capped at 100 for averaging with Win Rate, while the raw HPI and quota ratio remain visible in the report. Round HPI values and scores to whole numbers using the Value Standard; an exact .5 rounds up. If the quota is zero, an HPI score is undefined and the benchmark must be revised before rating.

If weights are randomized, average repeated trials within each test profile before averaging the three profiles. Use the same trial seeds and encounter set for the Base Mechanics reference and character runs.

## 5. HPI attribution

HPI is based on actual enemy HP removed and recorded by the Event and Tag system. Overkill does not count.

For each damage event and target:

1. Record actual HP removed (`applied`).
2. Replay the event from the same pre-event state with external enabling effects removed, while preserving the direct damaging action, target, and unrelated state. This is the attacker's baseline HP impact.
3. Credit the attacker with the lesser of actual HP removed and this baseline impact.
4. Treat any remaining actual HP removed as enabled HPI. Buffs, Vulnerability, Skill Points, Energy, Action Advance, and other sources receive credit only for this enabled portion.

For one enabling source, its credit is the enabled HPI it caused. When multiple sources jointly enable an outcome, measure each source's marginal impact by replaying with that source removed and the other sources retained. Allocate the enabled HPI among sources in proportion to their positive marginal impacts. Round to whole numbers and assign any rounding remainder in stable source-ID order so the assigned credits sum to the actual HP removed whenever positive marginal impacts exist. If none exist, leave the enabled portion unassigned and flag it in the report rather than double-counting it.

Triggered attacks such as Follow Up and Ricochet are direct damage events owned by the character whose mechanic deals the damage. The ally action that triggered them is not credited with the triggered damage unless it independently enables additional HP loss.

A resource gain with no downstream HP effect is recorded as unused or unconverted resource, not as a fixed HP amount. For example, if Sponsor increases Luna's applied damage from 12 to 24, Luna receives 12 HPI for her baseline contribution and Dawn receives 12 enabled HPI.

The primary HPI total is enemy HP removed, including enabled HP impact. Report ally HP restored, Shield absorption and Taunt redirects separately. These raw defensive metrics do not add directly to the HPI score. Healing, Shields and Taunt can earn enabled HPI when fixed-path replay shows they allowed a later observed attack to occur.

### Phase 1 implementation

[hpi_attribution.py](../hpi_attribution.py) replays damage snapshots with external Amplification and Vulnerability sources removed. Sponsor grants Amplification to the next Basic Attack. It includes overkill caps, Execute HP removal, and the ownership of triggered attacks. Ricochet replays its source damage before calculating its own damage.

The runner also maintains one fixed-path shadow per allied source. It removes that source's shared SP contributions, external energy grants and action advances, then checks which observed actions or turns remain affordable or ready. Dawn's starting SP and SP cap are included. Missing Soul Enhances reduce the multiplier on the observed targets. The shadow preserves observed targets and does not invent replacement actions. A turn or action unavailable in the shadow is credited as enabled HPI, with overlapping sources allocated using the marginal rule above. Resource gains from skipped actions are excluded from the corresponding shadow.

[defensive_attribution.py](../defensive_attribution.py) maintains a survival shadow per allied source. It removes that source's healing and Shields, applies recorded damage and HP costs, and checks whether later observed actions remain possible. Damage from actions unavailable in the shadow is eligible for enabled HPI under the marginal allocation rule. Raw HP restored, Shields granted and absorbed, HP spent, and Taunt redirects are reported separately per source. Unused Shields and healing that enables no later damage earn no offensive HPI.

For a successful Taunt that changes the primary target, the action records the normally selected target and the damage calculation for that target or Blast formation. The shadow without the successful Taunt uses that recorded normal target. It does not roll previously untested Taunts. Redirected HP loss is reported as damage taken by the taunter, not as HP prevented.

This is a fixed-path estimate. It retains observed actions, enemy state, status effects and random outcomes except for the recorded target fallback and source-removal gates. It does not simulate replacement actions, changes to enemy deaths, or secondary effects on a different target. Target-shape changes from missing Enhance stacks retain observed targets. Reports flag missing replay data in `pending_mechanisms`.

Use `python rating_report.py --team logan soul dawn luna` to select a four-character team. The default team remains unchanged.

The Phase 1 runner exposes `hpi_attribution` for each battle and `mean_attributed_hpi_by_actor` for each profile. Set `include_events=True` to retain per-event attribution records and the event trace. Verify with `python -m unittest -v`.

## 6. Win Rate and overall rating

For each test profile, calculate its Win Rate as `100 × wins / completed battles`. Average the three profile Win Rates equally, then round using the Value Standard:

```text
Win_Rate = round_nearest((WR1 + WR2 + WR3) / 3)
Overall_Rating = round_nearest((HPI_score + Win_Rate) / 2)
```

Calculate Win Rate over the same benchmark encounters and weighted test policies used for HPI. Report the number of completed battles with the percentage.

### Phase 1 scoring implementation

[Rating report](../rating_report.py) calculates the documented scores from completed battles. It averages the published, rounded reference quotas equally across the three Phase 1 lineups, and averages unrounded actual HPI and win rates equally across lineups and profiles before rounding. It rejects incomplete battles or pending HPI mechanisms and reports unassigned HPI without assigning it arbitrarily.

The `aggregate_team_ratings` helper averages each character's results equally across distinct team compositions using a common benchmark and quota. The current four-character roster supplies one four-character composition. See [Phase 1 Character Ratings](Phase%201%20Character%20Ratings.md) for results and limitations.

## 7. Full-team tests and individual character ratings

The test unit is a complete team composition, not an isolated character. Run each tested composition through the same three action profiles and benchmark encounter set. Attribute HPI to individual characters using the Event and Tag records, and record wins and losses for the full team.

For each character, calculate their HPI and the team's Win Rate within every composition in which they appear. Within a composition, average repeated trials within each action profile, then average the three profiles equally. Average the resulting composition-level HPI and team Win Rate equally across all tested compositions containing that character; do not let a composition receive extra weight solely because it has more battle repetitions. Then apply the HPI score and overall-rating formulas in this standard. This Win Rate describes the character's performance across the tested team contexts; it is not a causal estimate of that character's contribution to each win.

Initially, test every legal four-character combination in the roster. If exhaustive testing becomes too large, use a fixed balanced sample that gives characters and pairings comparable representation. Record the roster, tested compositions, number of runs, random seeds, and coverage so later ratings can be compared fairly.

## 8. Benchmark configuration required

Use the following initial encounter suite for every tested team composition:

| Encounter | Enemy lineup |
|---|---|
| Grunt group | 5 Grunts |
| Elite group | 2 Elites and 2 Grunts |
| Boss group | 1 Boss, 1 Elite and 2 Grunts |

For the Phase 1 Grunt pilot, evaluate three separate five-enemy lineups: five Monkeys, five Goblins, and five Slimes. This covers each defined Grunt kit without assuming an unapproved mixed formation. Run 25 paired trials per action profile using seeds 0 through 24. Use the same seed set across profiles and report a Wilson 95% confidence interval for Win Rate; report approximate 95% intervals for sampled HP impact.

Numerical ratings are comparable only when Base Mechanics and character runs use the same:

- Enemy formations, ability kits and damage types, and target-shape opportunities (tier stats, encounter lineups, action-category weights, and target selection are defined in the Base Mechanics Standard)
- Ally team context and starting resources
- Passive trigger opportunities
- Ultimate-check timing
- The fixed pilot seed set and trial count; later benchmark changes must record a new seed set or version

The Phase 1 configuration uses three lineups per tier and 25 paired seeds per profile. The Grunt lineups contain five identical Grunts. Each Elite lineup contains Tiger, Unicorn and two different Grunts. Each Boss lineup contains Bear, one Elite and two different Grunts. Tiger appears in two Boss lineups and Unicorn in one. The listed formation order determines Blast adjacency. All nine lineups have equal weight. Earlier published ratings used the previous formations and require a fresh run for comparison.

## 9. Event reporting

A character rating report should include:

- HPI quota and actual attributed HPI
- HPI score and raw actual-to-quota ratio
- Win Rate and completed battle count
- Results for each of the three test profiles
- Direct HP loss, enabled HP impact, unused resources, and any unscored defensive HP impact
- Benchmark configuration and random-trial details

## 10. Support and Rune outcome checks

HPI measures enemy HP removed. Dawn's starting and maximum Skill Points are
credited when the fixed-path replay finds that they enabled observed damage.
Unused capacity earns no HPI. Dark Matter uses an additional paired combat
replay with that wearer's delay disabled. When a matching enemy action knocks
out an ally earlier in the replay, subsequent observed actions by that ally
can be credited to the delay source until revival. Credit is transferred from
observed damage using the existing attribution rules.

The replay compares enemy action order and mechanic IDs and requires the
delay to precede the earlier attack. It can also match an attack that never
occurs in the observed battle. Diverging targets and random draws can affect
the comparison, so this is an estimate. Nonlethal threats and unmatched
actions receive no delay credit. The implementation currently covers Dark
Matter; additional delay mechanics need their own replay controls.

Run `python utility_benchmark.py --workers 4` to measure outcome sensitivity
to Dawn's passive and each equipped Rune effect. The benchmark keeps team
composition, Rune stats, encounter, profile and seed fixed while disabling one
effect at a time. It tests all four-character combinations, rotates balanced
Rune stats across seeds and reports win-rate differences by tier and approximate
paired-seed intervals. Rune stats remain equipped in the disabled run.

These differences measure the effect of removing a mechanic in the tested
context. Random draws and battle paths can diverge after removal. The results
are separate from HPI and do not change the rating formula. Adding utility
credit to HPI would require a validated method for replaying enemy timing and
survival without double-counting damage.

Dawn's Ultimate can also be tested as a whole or with its Action Advance and
Skill Point restoration disabled independently. The suppressed Ultimate still
spends energy. Run `python utility_benchmark.py --effect dawn.investment_ultimate`
and repeat `--effect` to select additional effects.

Run `python dawn_ultimate_benchmark.py --workers 4` to count Ultimate uses,
actual Skill Points restored and self targets. It also compares the default
highest-Attack targeting policy with a policy that prefers another ally.
See [the Phase 1 usage results](../Reports/phase1-dawn-ultimate-usage.json).

## 11. Defensive HPI validation

Run `python defensive_hpi_audit.py --workers 4` to check event-level and
battle-level credit conservation, deterministic replay and equivalence of
compact and full attribution. Compact reports omit per-event records. The
audit measures attribution time on the first seed across all contexts.

Run `python defensive_utility_validation.py --workers 4` to compare paired
battles with Logan's Siphon, Shield protection or Taunt, or Luna's Dark Matter
disabled individually. The Shield comparison retains its HP and SP costs.
The report includes win-rate changes, team enemy HP removed and baseline
wearer HPI. Wearer enabled HPI includes all of that wearer's enabling effects.

See [the accounting audit](../Reports/phase1-hpi-audit.json) and
[the defensive comparisons](../Reports/phase1-defensive-utility-validation.json).
The comparisons measure outcome sensitivity. They do not establish a conversion
from win-rate points or prevented damage into HPI. Random paths can diverge
after an effect is removed. Validate on separate seeds before revising credit
rules. Action Delay replay remains subject to the limitations in section 10.

Routine runs use 25 seeds. Use `--seed-count 50` or a larger count for additional validation. Five balanced Rune rotations receive five seeds each in the default run.


## Stun and Shred

Stun records the source of each skipped enemy turn. The defensive metrics report
`enemy_turns_stunned` even when no offensive HPI can be established.

For a consumed Stun, run a paired trace with that source's Stun disabled.
When the skipped enemy action would have knocked out an ally, credit the
Stun source for subsequent observed damage by that ally during the shadow's
downed interval. This uses the same conservative survival rule as Action Delay.
The credit is transferred from the attacker's HPI and is shared with other
enabling sources through the existing allocation rules. A nonlethal skipped
turn receives no offensive HPI under this rule. Divergent traces can also
prevent credit. No fixed value is assigned per Stun.

Shred is replayed on each Physical or Magical damage event using the relevant
Defense with and without the source's Shred. The source receives only the
additional observed HP loss. Its own unassisted damage remains direct credit.
True damage receives no Shred benefit. See the [Shred Standard](Shred%20Standard.md).
