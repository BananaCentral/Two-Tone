# Reborn Legacy Parity

## Status

Controlled comparisons pass for base stats, damage and defense arithmetic, basic attacks, isolated skills and ultimates. Full battle parity remains unverified. The Rust action policy and random number generator differ from the Python simulator, so matching seeds do not establish matching battle outcomes.

## Reference cases

The fixtures in `reborn/parity` are generated from the pure Python engine with native acceleration disabled. They cover 2,000 damage calculations, 1,000 Shred and penetration combinations, 16 character and enemy stat lines, all nine character basics and ultimates, eight isolated skills, and Soul and Dawn skill rotations. The comparisons check selected HP, shield, energy, SP and amplification values. They do not compare every status, event, target choice or proc outcome.

Additional fixtures compare all six enemies’ available attacks, including special and ultimate effects, and the nine rune sets at two and four pieces. Rune checks cover isolated skills, skill-to-basic rotations, Unity advances, Thorns reflection and Sharpness with critical buffs. Enemy action selection and passive rolls are controlled in these cases.

```sh
python3 reborn/parity/generate_cases.py --check
cargo test --offline --manifest-path reborn/Cargo.toml
```

Run the generator without `--check` to refresh fixtures after an intentional Python rule change. Review fixture changes alongside the rule change.

## Corrections

- Bear’s Sharp Claws now applies its defense ignore.
- Shred rounds remaining defense after combining reductions. Lily’s penetration remains based on original defense. Armored Assault uses shredded defenses.
- Aurora’s basic deals true damage.
- Reflection resolves after all direct hits in an attack.
- Soul spends at most five SP on Enhance. Logan’s Blood Shield no longer grants energy. Shade’s Eclipse costs one SP outside Desolated Prison.

- Unity now triggers for Logan’s Blood Shield when another ally is present. Two-piece Unity and Thorns retain their fractional percentages. Sharpness is applied before subsequent critical buffs.

The rules version is 7 to invalidate cached results from before these changes.

## Remaining validation

1. Expand comparisons to status durations, successful and failed procs, enemy targeting, and mixed rune interactions under controlled inputs.
2. Compare turn order and event order using scripted actions and controlled rolls. Include deaths, reactions and multi-target attacks.
3. Decide how the rating action policy should relate to the legacy policy. Validate distributional behavior over many seeds once the policy is aligned or the differences are documented.
4. Build and validate the full rating pipeline after these checks. Existing Rust determinism tests establish repeatability within Rust, including across worker counts, and do not establish Python parity.
