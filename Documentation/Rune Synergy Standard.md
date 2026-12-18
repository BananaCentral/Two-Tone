# Rune Synergy Standard

## Team loadouts

The unified benchmark selects a complete four-character loadout for each formation. It evaluates legal four-piece and two-plus-two builds using the affinity rules in `rune_synergy.py`. The same team is simulated once per encounter, action profile and seed. Every member equips four Runes.

Rune trigger compatibility is checked first. Each matching kit or teammate affinity contributes one vote. A full set contributes two copies of its affinity score, while a mixed set contributes one score from each set. Distinct matched links break ties, followed by stable Rune IDs. A teammate match counts once per rule.

These are recommendations from declared tags. They do not establish that a build has the highest possible win rate. Use `--exhaustive-runes` for the older single-wearer combat comparison.

## Main and substats

Attack is favored for DPS kits, HP for support, Shield or Vitality kits, and Speed for turn frequency. Hybrid kits can favor all three. Remaining distinct slots favor HP for DPS or Attack for support. Each Rune has one main and two different substats. The allocator balances the preferred stats using normalized stat value across the four slots, with seed-based tie rotation.

The allocation is identical for a character and seed across set choices. The five rotations repeat across the default 25 seeds. The independent reference quota retains its balanced stat-only setup.

## Reporting

Character ratings use the recommended team loadouts. Rune ratings describe the Elite/Boss win rate of the team contexts where the build was selected. The representative build is the most frequently selected build for that character. The report includes all selected builds and per-team loadouts. Scores from different selected contexts can reflect different teammates.

Extend `AFFINITIES` when adding a Rune or a new interaction. Ability requirements must occur on the same ability. Update kit tags when mechanics change and verify the recommendations with controlled combat tests as needed.
