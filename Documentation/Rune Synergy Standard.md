# Rune Synergy Standard

## Team loadouts

The full benchmark equips every team member with four Runes. Tag affinities shortlist up to seven legal four-piece builds and seven legal two-plus-two builds once per wearer across all of their selected formations. Every shortlisted build is tested in each of those formations. Each build is tested with up to three stat allocations on selection seeds. Only its best stat allocation needs scoring battles. Other allies retain their recommended loadouts during that comparison.

Rune trigger compatibility is checked first. Each matching kit or teammate affinity contributes one vote per formation. Scores are summed across the wearer's selected formations. A full set contributes two copies of its affinity score per formation, while a mixed set contributes one score from each set. Distinct matched links across formations break ties, followed by stable Rune IDs. Battle results do not influence the synergy shortlist.

Armored Assault additionally scores the change in damage Attack relative to
the wearer's base Attack. Its score uses the appropriate two- or four-piece
Defense multiplier. This estimate guides shortlisting and excludes combat
buffs and enemy mitigation. Its stat allocation favors both Defenses and
reduces the priority of Attack scaling. The first stat candidate for an
active Armored Assault set includes both Defenses on all four pieces.

## Rune stat allocation standard

Every Rune has three distinct stat allocations. Each grants 25% of the shared baseline value in `runes.BASE_VALUES`, independently of the wearer’s base stats. Four pieces can therefore grant up to +100 HP, +20 Attack, +4 of either Defense, +20 Speed, or +10 percentage points of Critical Chance. These maxima cannot all be reached together.

### Candidate generation

The allocator generates up to three distinct stat totals per wearer, team and Rune build. Each candidate uses four legal pieces. It reads the following information.

- `STAT_SYNERGIES` maps stats to ability scaling and critical eligibility tags. HP and Speed also have universal combat value.
- `RUNE_STAT_AFFINITIES` maps every Rune to stats that support its effect and the wearer ability required for that link. Only active two- or four-piece sets contribute. Four-piece effects receive full weight and two-piece effects half weight.
- `TEAM_STAT_AFFINITIES` maps incoming, directed team synergy links to stats that benefit the recipient. Ability requirements must match the same ability. Each provider effect counts once.
- Base stat values break close priority ties using marginal gains. Defense uses a neutral tie breaker because its value depends on incoming attacks.

The `synergy` candidate combines these priorities. Alternative policies favor balanced stats, Critical Chance, survival, offense or one Defense. The first three distinct totals are retained. These priorities are heuristics for selecting candidates, not measured win rates. A candidate may omit a stat, and critical eligibility alone does not establish that investing in Critical Chance is best.

Layouts stay fixed across seeds. The benchmark selects the best allocation on selection seeds and evaluates it on independent scoring seeds. `stat_shortlists_by_build` records the candidates for each wearer, team and build. The top-level `stat_shortlists` provides context-free examples.

### Adding content

1. Add character abilities and their actual scaling and critical eligibility in `CHARACTER_SCALING` in `content_tags.py`. Distinguish source HP from target HP. Do not tag fixed damage as independently critical unless the combat engine rolls it.
2. Add Rune activation metadata and kit affinities, then add an entry in `RUNE_STAT_AFFINITIES`. Use an empty entry when the Rune has no special stat interaction.
3. Add any new directed buff or debuff to the team synergy rules and `TEAM_STAT_AFFINITIES` when it changes a recipient’s stat benefit.
4. For a new stat, update the stat model, `STAT_NAMES`, `BASE_VALUES`, `STAT_TAGS`, `STATS` and `STAT_SYNERGIES`. Define its combat effect and marginal tie breaker before use.
5. Run `python -m unittest discover`. The benchmark validates allocation metadata before running.

## Reporting

Character ratings pool scoring-seed results for the combination selected in each formation. Rune ratings score each build's stat allocation chosen on selection seeds. The representative build is the most frequently winning build. The report includes all candidates and their formation coverage.

Extend `AFFINITIES` when adding a Rune or a new interaction. Ability requirements must occur on the same ability. Update kit tags when mechanics change and verify the recommendations with controlled combat tests as needed.

Thorns gains affinities when the wearer can Shield themselves, Taunt, increase their own maximum HP through Vitality, or heal through Siphon. Self-targeting effects are identified by their effect tag and `target.self` on the same ability. Taunt draws eligible attacks toward the shielded wearer, creating more opportunities for Reflect. Reflected damage that removes HP can trigger Siphon. Shields from other teammates remain a separate affinity.

## Full benchmark

Run `python phase1_balance_benchmark.py` to test up to seven tag-ranked full builds, seven tag-ranked mixed builds, and three distinct stat allocations per wearer and formation. Each candidate replaces only that wearer's build and stats. The same shortlist is used in every formation for that wearer. The other three allies retain their recommended, fully equipped loadouts. Identical team loadouts share battles. A shared pool of connected teams maximizes total synergy subject to even appearance limits. Every selected appearance counts toward each member’s rating. With ten characters, the seven-formation cap gives 17 four-person teams. Eight characters appear seven times and two appear six times. All appearances count. Use `--stat-count 1` or `--stat-count 2` for a smaller comparison.

The shortlist caches individual seeds by default in `.cache/equal-stat-shortlist.sqlite3`. Use `--no-cache` for a fresh run or `--cache-path` to choose another database. Worker count defaults to the available CPU budget, capped at eight. Workers return aggregated results while the cache retains individual seeds. The unified benchmark defaults to 100 seeds.

Stat candidates are generated per wearer, team and Rune build using the allocation standard above. Duplicate totals are removed. Each candidate uses four legal Runes with three equally valued stats each.

Candidates rank by team win rate on selection seeds, with tag rank and stat rank breaking ties. Character ratings pool scoring results for the selected candidate from each formation. The report lists every tested candidate and the winners by team. Rune ratings use wins divided by battles across all encounters in each build's tested formations.

The default 100 seeds are split into selection seeds 0–49 and scoring seeds 50–99. All candidates use the same split. Every stat allocation is tested during selection. Scoring runs only the selection-best stat allocation for each build and formation. Identical setups share results. Candidate rows without scoring results have null scoring metrics and retain their selection metrics. Selection metrics choose builds and stats, and scoring metrics use the held-out seeds. The nine fixed enemy lineups remain unchanged. Custom runs split the supplied seed sequence in half, with an extra scoring seed when the count is odd. At least two distinct seeds are required.

Published character ratings are ordered by descending win rate. Rune ratings are ordered by descending overall win rate across all encounters. Ties use alphabetical names. Candidate results display scoring win rates, with selection rank and the selected build recorded separately.


## Reborn configuration budget

The default budget is seven full builds and seven mixed builds per wearer,
with up to three stat allocations per build and seven team appearances.
The formation planner uses a strict cap for budgets of six or seven. It
maximizes the number of balanced teams and then total synergy with SciPy.
Without SciPy, a deterministic balanced search improves the pool by swaps
and may find a lower-synergy solution. Historical budgets of five or fewer
retain their previous appearance behavior for report comparisons.

The 100-seed uncached Rust run with eight workers took 11.72 seconds on the
test host. It requested 5,140,800 battles and executed 5,027,400 after sharing
identical results. See `Reports/reborn-phase1-7x7-100-seeds.json.gz`.
