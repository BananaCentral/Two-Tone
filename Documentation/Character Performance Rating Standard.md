# Character Performance Rating Standard

## Measurement

The overall rating is the observed team win rate, expressed as a percentage. Each character is evaluated in connected team formations with equipped Runes. A team win rate describes the whole team's performance in that context.

## Full benchmark

Use 20 distinct seeds by default. Seeds 0–9 select builds and stat allocations. Seeds 10–19 independently score the selected allocations. Joint validation uses scoring seeds to test selected builds together.

The benchmark uses three weighted action profiles and nine fixed enemy lineups. Full and mixed builds are shortlisted separately, with up to five of each and three stat allocations per build. See the [Rune Synergy Standard](Rune%20Synergy%20Standard.md) for selection and reporting details.

Incomplete battles are excluded from valid ratings by raising an error. Ratings are sensitive to team composition, encounter mix and sample size.
