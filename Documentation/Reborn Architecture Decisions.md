# Two-Tone Reborn Architecture Decisions

This record tracks architectural decisions for Two-Tone Reborn. Add a new entry when a significant decision is made and record any later revisions here.

## 001 — Develop the simulation core in Rust

- **Status:** Accepted
- **Date:** 2026-12-21

### Decision

Develop the Reborn combat engine, battle simulator, and rating runner in Rust. Keep the legacy implementation available on the `Legacy` branch as a reference. Develop Reborn on `Reborn`.

### Reasons

- Native compilation and explicit data structures give us control over the cost of each simulated battle.
- Rust's ownership and type system help catch memory and concurrency errors in safe code.
- Independent battles can run in parallel with reproducible seeds.
- Cargo provides a common workflow for building and testing the engine.

### Validation

Rust alone does not guarantee faster ratings. Benchmark a representative combat slice and compare cold-run throughput, end-to-end time, memory use, and worker scaling against the legacy implementation on equivalent workloads. Verify mechanics with deterministic tests.

### Scope

The playable interface can be chosen separately. Preserve the game rules and win-rate rating goals as the new engine is developed. Record any changes to those rules explicitly.
