# Reborn Legacy Parity

## Status

Controlled comparisons pass for base stats, damage and defense arithmetic, basic attacks, isolated skills and ultimates. Controlled full-battle comparisons also pass. General stochastic and rating-policy parity remain unverified. The Rust action policy and random number generator differ from the Python simulator, so matching seeds do not establish matching battle outcomes.

## Reference cases

The fixtures in `reborn/parity` are generated from the pure Python engine with native acceleration disabled. They cover 2,000 damage calculations, 1,000 Shred and penetration combinations, 16 character and enemy stat lines, all nine character basics and ultimates, eight isolated skills, and Soul and Dawn skill rotations. The comparisons check selected HP, shield, energy, SP and amplification values. They do not compare every status, event, target choice or proc outcome.

The scripted battle fixture covers 20 battles and 984 turns across four formations and five fixed rolls. It includes all ten characters and six enemies, with mixed rune effects. Each turn compares the acting unit, SP, HP, shields, energy, stun, vulnerability, exact action progress, and ordered direct damage events. Terminal outcomes are compared as well. The Python script mirrors the Rust action policy for these cases. HP is scaled to extend encounters. Fixed rolls are injected only in Rust tests; production randomness is unchanged. Derived damage event order and all internal status fields are not compared exhaustively.

Additional fixtures compare all six enemies’ available attacks, including special and ultimate effects, and the eight active rune sets at two and four pieces. Rune checks cover isolated skills, skill-to-basic rotations, Unity advances, Thorns reflection and Sharpness with critical buffs. Enemy action selection and passive rolls are controlled in these cases.

```sh
python3 reborn/parity/generate_cases.py --check
cargo test --offline --manifest-path reborn/Cargo.toml
```

Run the generator without `--check` to refresh fixtures after an intentional Python rule change. Review fixture changes alongside the rule change.

## Corrections

- Bear’s Sharp Claws now applies its defense ignore.
- Shred rounds remaining defense after combining reductions. Lily’s penetration remains based on original defense.
- Aurora’s basic deals true damage.
- Reflection resolves after all direct hits in an attack.
- Soul spends at most five SP on Enhance. Logan’s Blood Shield no longer grants energy. Shade’s Eclipse costs one SP. Desolated Prism replaces the older Desolated Prison design.

- Unity now triggers for Logan’s Blood Shield when another ally is present. Two-piece Unity and Thorns retain their fractional percentages. Sharpness is applied before subsequent critical buffs.

- Radiant Glow and Bear recoil now honor damage modifiers and shields.
- Reaction ordering follows the legacy engine for siphon, ricochet, rune echo, follow-ups, Shade, and action advances.
- Luna’s existing marks can react while she is dead or stunned. Shade’s Eclipse no longer grants energy to defeated allies.
- Ultimate reactions share the correct turn opportunity for Shade’s trigger tracking.

The rules version is 8 to invalidate cached results from before these changes.

## Remaining validation

1. Extend controlled cases to additional status fields, derived event order, and targeting edge cases.
2. Decide how the rating action policy should relate to the legacy policy. Validate distributional behavior over many seeds once the policy is aligned or the differences are documented.
3. Build and validate the full rating pipeline. Existing Rust determinism tests establish repeatability within Rust, including across worker counts, and do not establish Python parity.
