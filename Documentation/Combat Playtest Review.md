# Combat playtest review

The exploratory run covered all 11 characters, all 8 full Rune sets and all
28 two-set combinations. Each character was tried in three team contexts,
against named character squads, with eight seeds per build and context.
That is 9,504 simulated battles. Detailed traces were also captured for
Amplify, Eternal Sun + Thorns and Sharpness in each context.

This uses the mechanics-only automatic policy, which favors Skills whenever
eligible and activates available Ultimates immediately. It is useful for
observing interactions and resource pressure, but it cannot evaluate human
target selection or deliberate Ultimate timing. Matchups and equipment were
fixed by the example, so these results are exploratory and are unsuitable as
a balance ranking.

## Observations

- Soul's Enhance provides a satisfying payoff for spending shared SP. Teams
  can struggle to fund repeated Enhances.
- Dawn's resource support is appealing, though her automatic ally targeting
  and skill use can make support timing difficult to assess.
- Dylan's marked-target execution is satisfying when it lands. He depends
  heavily on reaching targets before the opposing team acts.
- Luna's Ricochet made repeated team attacks feel connected. A traced
  Eternal Sun + Thorns matchup recorded 162 HP loss from Ricochet.
- Logan's shields and siphon make a sturdy core. Paying HP for shields creates
  a meaningful risk when pressure is high.
- Lily's shred and repeated full AoE skills felt effective with magical allies.
  Physical and True attackers get less value from her ultimate's buff.
- Tsunade's repeated action advances and stun chances make her active turns
  exciting. Her low base Speed makes Momentum important.
- Angel's changing skill shapes add variety. The sequence can be awkward when
  the next mode does not match the remaining enemies.
- Aurora's Glow and ally-driven action advance reward sustained pressure.
  Short fights can end before her stacks pay off. Critical Chance investment
  has no benefit to her own noncritical attacks.
- Shade's healing and energy support are useful. The 120-energy Ultimate
  makes the follow-up window slow to arrive, and proc support depends on allies.
- Zero's DoT cap and stack doubling create a clear partnership with Aurora.
  His value is more conditional without active DoT sources.

## Rune impressions

- Amplify rewards skill-to-basic sequences and can sit unused on skill-heavy
  automatic policies.
- Recycle eases shared SP pressure, especially for expensive teams.
- Aftermath gives attacking Skills a satisfying extra damage payoff.
- Unity rewards targeted ally Skills and offers team-wide tempo.
- Dark Matter is appealing for tempo, especially on frequent Ultimate users.
  Target immunity prevents repeated delays on the same enemy.
- Eternal Sun helps skill users reach Ultimates and pairs naturally with
  energy-hungry kits.
- Thorns works best with reliable shields and enemy pressure. Its value can
  fade when the wearer is ignored.
- Sharpness is straightforward on crit-capable damage dealers. Aurora cannot
  critically strike, so the set's critical bonuses do nothing for her attacks.

Mixed sets offer flexibility. Full sets concentrate their effects and are
especially appealing when a kit reliably triggers them. These impressions
are subjective and depend on the automatic policy.

## Reproduce

```sh
python3 reborn/rust_toolchain.py run -- cargo run --release --offline --manifest-path reborn/Cargo.toml --example playtest_review > playtest.tsv
```

## Turn-by-turn playtest

Three additional battles used temporary interactive controls for the allied
side. Actions, targets, Ultimate timing and Soul's Enhance count were chosen
from the evolving battle state. Opponents used the engine's default policy.
The temporary controls were removed after the session.

| Allied team | Opposing team | Result |
|---|---|---|
| Zero, Aurora, Luna, Shade | Lily, Logan, Dawn, Tsunade | Loss |
| Dawn, Soul, Lily, Logan | Zero, Aurora, Luna, Shade | Win |
| Dylan, Angel, Tsunade, Lily | Soul, Dawn, Logan, Luna | Loss |

The first battle used no runes. The latter two used mixed rune sets.

Dawn advanced Soul after his first enhanced attack and restored shared
resources. Soul then spent five SP on Enhance. Logan's shields absorbed
multiple incoming attacks. In the third battle, Dylan eliminated Dawn early,
but Soul's follow-ups triggered a large Luna Ricochet reaction. One such
reaction dealt 59 HP to each of two allies.

These three games illustrate decisions and interactions. They provide too few
samples to establish character balance.
