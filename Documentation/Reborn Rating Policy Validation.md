# Reborn rating policy validation

## Approved profiles

Ratings use exactly three weighted profiles.

| Profile | Basic | Skill | Ultimate |
|---|---:|---:|---:|
| Basic-focused | 75 | 25 | 25 |
| Skill-focused | 25 | 75 | 75 |
| Balanced | 50 | 50 | 50 |

Basic and skill weights are normalized over legal actions. Ultimate weight is
the chance to use an eligible ultimate at each check. Single-target selection
uses 50% lowest HP, 30% highest HP and 20% random, with random tie breaking.
Blast selection maximizes targets and randomly breaks ties. Dawn targets the
highest-attack eligible ally, breaking ties randomly. Soul selects 1, 3 or 5
Enhance uses with weights 40, 30 and 20, restricted to affordable counts.
Shade's active prison and Aurora's free skills have their existing exceptions.

## Policy experiment

The probe runs the three profiles on the pure Python combat engine with fixed
loadouts and matched seed ranges. Three teams collectively include all ten
kits. Three encounters cover grunt, elite and boss formations.

With seeds 0–99, there were 900 battles per profile.

| Profile | Wins | Win rate |
|---|---:|---:|
| Basic-focused | 741 | 82.33% |
| Skill-focused | 878 | 97.56% |
| Balanced | 843 | 93.67% |

These results describe the selected configurations. They do not establish
Rust engine equivalence or replace the full rating benchmark. The JSON includes
per-configuration results and paired profile differences with approximate 95%
intervals based on variation across seed indices.

The recorded output is in `reborn/parity/policy_probe_100.json`.

```sh
python3 reborn/parity/policy_probe.py --seeds 100
```

## Remaining integration

1. Implement the three weighted profiles in Rust for rating runs. Test action,
   target and ultimate probabilities and legal-action exceptions.
2. Support the five-enemy grunt lineups in the Rust scheduler and hit storage.
   The current engine supports up to four enemies.
3. Run distribution comparisons using the actual Rust engine and legacy engine
   on matched loadouts, profiles and encounters. Compare win rates and turn
   counts with uncertainty intervals over independent seeds.
4. Connect the rating runner to the existing team, Rune and stat shortlist
   selection rules. Use 10 seeds split into selection and scoring, all nine
   encounters and three profiles, with independent scoring for each selected
   allocation. Validate coverage and complete outcomes before publishing.
