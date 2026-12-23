# Character synergy tags

The content catalog records character roles, ability effects and scaling, and base-stat traits. Enemy profiles remain separate from playable characters and cannot equip Runes.

## Strengths and weaknesses

Character strengths describe capabilities such as sustain, control, area damage and follow-ups. Weaknesses describe situations where a teammate can help, such as shared Skill Point demand or reliance on allied attacks.

Each character's stat traits are derived from its current base stats and the shared stat baselines. A stat at or above 120% of baseline receives a strength tag. A stat at or below 80% receives a weakness tag. Intermediate values retain their ordinary stat tag.

## Selection

Tags describe potential interactions and support catalog searches. The
[Hierarchical Performance Testing Standard](Hierarchical%20Performance%20Testing%20Standard.md)
uses measured win rates to select teams, Rune sets and stat allocations.
All legal candidates are eligible regardless of tag connections.

Shadow Cast increases Logan's taunt targeting chance from 25% to 31% with
one living Shade. The engine applies the same relative chance calculation
used for other procs.

## Inspection

Run `python3 content_tags.py character` to inspect character tags, strengths,
weaknesses and stat traits. Add kit traits in `CHARACTER_TRAITS` and matching
support rules in `WEAKNESS_RESPONSES` in `content_tags.py`.
