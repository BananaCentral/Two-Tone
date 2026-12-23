# Character synergy tags

The content catalog records character roles, ability effects and scaling, and base-stat traits. Enemy profiles remain separate from playable characters and cannot equip Runes.

## Strengths and weaknesses

Character strengths describe capabilities such as sustain, control, area damage and follow-ups. Weaknesses describe situations where a teammate can help, such as shared Skill Point demand or reliance on allied attacks.

Each character's stat traits are derived from its current base stats and the shared stat baselines. A stat at or above 120% of baseline receives a strength tag. A stat at or below 80% receives a weakness tag. Intermediate values retain their ordinary stat tag.

## Selection

The formation picker scores directed ability synergies and covered weaknesses. Each covered need contributes one point per recipient, even when several teammates can cover it. Self-coverage is excluded.

Rune shortlists use character traits alongside ability and teammate tags. Stat allocations consider base values, ability scaling, active Rune effects and applicable team support. These scores generate candidates for combat testing.

## Inspection

Run `python3 content_tags.py character` to inspect character tags, strengths, weaknesses and stat traits. Run `python3 content_tags.py teams --size 4` to inspect team scores and weakness coverage.

Add new kit traits in `CHARACTER_TRAITS` and matching support rules in `WEAKNESS_RESPONSES` in `content_tags.py`. Rune affinities are defined in `rune_synergy.py`.
