# Character synergy tags

The content catalog records character roles, ability effects and scaling, and base-stat traits. Enemy profiles remain separate from playable characters and cannot equip Runes.

## Strengths and weaknesses

Character strengths describe capabilities such as sustain, control, area damage and follow-ups. Weaknesses describe situations where a teammate can help, such as shared Skill Point demand or reliance on allied attacks.

Each character's stat traits are derived from its current base stats and the shared stat baselines. A stat at or above 120% of baseline receives a strength tag. A stat at or below 80% receives a weakness tag. Intermediate values retain their ordinary stat tag.

## Selection

The formation picker scores distinct directed interactions. A provider's effect and a covered need for the same effect count once for each recipient. Separate providers receive separate credit. Self-coverage is excluded.

Attack-trigger interactions use the source's base action frequency. The picker also estimates shared Skill Point pressure from the rating action policy, including Soul's repeated Enhance spending. This estimate excludes opening free casts and ultimate income. It cannot predict exact targeting, buff uptime or enemy matchups.

Rune shortlists group descriptions of the same mechanical reason before scoring. Stat allocations use links to establish eligibility and rank candidates by estimated relative stat gains. Defense gains use Phase 1 enemy basic attacks as samples, including Mixed damage and Defense Ignore. These estimates generate candidates for combat testing.

Shadow Cast increases Logan's taunt targeting chance from 25% to 31% with one living Shade. The engine applies the same relative chance calculation used for other procs.

## Inspection

Run `python3 content_tags.py character` to inspect character tags, strengths, weaknesses and stat traits. Run `python3 content_tags.py teams --size 4` to inspect team scores and weakness coverage.

Add new kit traits in `CHARACTER_TRAITS` and matching support rules in `WEAKNESS_RESPONSES` in `content_tags.py`. Rune affinities are defined in `rune_synergy.py`.
