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

## Rust integration

Use `Prepared::with_rating_profile` with `RatingProfile::BasicFocused`,
`RatingProfile::SkillFocused`, or `RatingProfile::Balanced`. Rating decisions
use separate action and target random streams. The rating mode requires named
allies and non-character enemies. Existing mechanics-only simulations remain
available for regression tests.

Tests for profile frequencies, target eligibility, Soul's affordable Enhance
counts, repeatability and randomized turn ties are included in the Rust module.
Rating mode uses a separate seeded stream for turn ties. Mechanics-only mode
retains its deterministic formation-order tie break.

## Rust and Python distribution check

The probe compares three teams, two four-enemy encounters and three profiles
with fixed two-piece Sharpness and two-piece Thorns loadouts. Each cell uses
1,000 seeds. Rust and Python use different random generators, so comparisons
use win distributions and mean turns.

| Profile | Rust wins | Python wins |
|---|---:|---:|
| Basic-focused | 4,835 / 6,000 | 4,663 / 6,000 |
| Skill-focused | 5,629 / 6,000 | 5,583 / 6,000 |
| Balanced | 5,404 / 6,000 | 5,351 / 6,000 |

Randomizing rating turn ties reduced the average Rust advantage across cells
from 3.06 to 1.51 percentage points. Some individual cells still show a
measurable gap. Distribution parity remains unverified. The per-cell results
and approximate intervals are in `reborn/parity/rating_comparison_1000.json`.

```sh
cargo build --release --offline --manifest-path reborn/Cargo.toml --example rating_probe
python3 reborn/parity/compare_rating.py --seeds 1000
```

## Follow-up investigation

The rating scheduler now advances to the next ready instant before checking
ultimates, then refreshes readiness before selecting an actor. Tiger's permanent
Swift bonus and slows now combine additively against its unboosted speed.
Fixed-roll fixtures compare outcomes and turn counts against the Python runner
for 1,080 solo cases and 216 team cases. These fixtures exercise all ten kits,
the three profiles and selected roll boundaries. They do not prove equality for
all possible random sequences.

After these fixes, the following distribution probes used 500 seeds per cell,
three teams, two four-enemy encounters and three profiles. Values are mean
Rust-minus-Python win-rate differences across the 18 cells.

| Loadout | Difference |
|---|---:|
| Two Sharpness, two Thorns | +1.08 pp |
| Four distinct sets | +0.78 pp |
| Four Sharpness | +0.82 pp |
| Four Thorns | +0.79 pp |

The engines use different random generators. The residual differences remain
unresolved, and the intervals reported by the probe are approximate per-cell
intervals without multiple-comparison correction. A solo probe is also available
to isolate individual kits from team and Rune interactions.

```sh
python3 reborn/parity/rating_cases.py --check
cargo build --release --offline --manifest-path reborn/Cargo.toml --examples
python3 reborn/parity/compare_rating.py --seeds 500 --loadout mixed
python3 reborn/parity/compare_solo_rating.py --seeds 500
```

## Full formation and shortlist integration

The scheduler and hit storage now support four allies and five enemies.
The new formation fixture checks 324 fixed-roll cases across all nine
formations and three profiles. A 100-seed distribution probe covers 81 cells
across three teams. Its mean Rust-minus-Python difference was −0.11 percentage
points. Per-cell results are in `reborn/parity/rating_all_formations_100.json`.
This sample does not establish equivalence.

The Rust combat adapter runs under the existing Python team, Rune and stat
selection rules. The full cold run uses all nine formations and all three
profiles, with five selection seeds and five independent scoring seeds.
The shared team pool contains 13 teams and 52 character appearances.
Two characters appear six times to complete the pool.

## Cold benchmark

One run per engine used eight workers on this workspace. The Python reference
used its pure Python combat engine. Times include selection and report preparation.

| Engine | Seconds | Executed battles |
|---|---:|---:|
| Rust | 13.422 | 274,860 |
| Python | 77.850 | 274,995 |

Rust was 5.80 times faster in this run. Both requested 280,800 candidate
battles. Identical configurations share results within a run. Different
selected allocations account for the small difference in executed counts.
The Rust one-worker run produced identical ratings and candidate results to
the eight-worker run.

The mean absolute character rating difference was 1.82 percentage points,
with a maximum of 4.00 points. Selected builds often differed. Five scoring
seeds and different random generators limit the precision of this comparison.
These ratings remain provisional for cross-engine balance decisions.

Reports are in `Reports/reborn-phase1-cold.json.gz`,
`Reports/python-phase1-cold.json.gz` and `Reports/reborn-phase1-comparison.json`.

```sh
cargo build --release --offline --manifest-path reborn/Cargo.toml --lib --examples
python3 -m unittest reborn.parity.test_native_engine
python3 reborn/parity/compare_rating.py --seeds 100 --all-formations
python3 reborn/run_rating.py --workers 8
python3 reborn/run_rating.py --engine python --workers 8
python3 reborn/compare_reports.py Reports/reborn-phase1-cold.json.gz Reports/python-phase1-cold.json.gz
```

The Rust adapter currently requires a cold run. Persistent caching needs a
separate engine-specific cache namespace before it can be enabled safely.
