# Reborn trace profiling

Normal simulation and rating runs do not generate detailed events or invoke
validation. Call `detailed_trace` for a selected battle and pass the returned
events to `validate_trace` when checking a trace. The example below measures
all three paths using the same seeds and prepared fixtures.

```sh
cargo test --release --offline --manifest-path reborn/Cargo.toml
cargo run --release --offline --manifest-path reborn/Cargo.toml --example profile_trace -- 1000 5
```

The profiler runs three roster teams against the same mixed enemy formation,
with mixed runes and the balanced policy. Each round runs 3,000 battles per mode.
It rotates mode order, reports wall-clock medians across five rounds and checks
that outcome and turn-count checksums match. Trace records are retained in
memory for each battle and discarded after use. JSON serialization is excluded.

## Measured results

| Mode | Median per 3,000 battles |
| --- | --- |
| Normal | 0.0286 s |
| Detailed trace | 1.3476 s |
| Detailed trace and validation | 1.3719 s |

Detailed tracing was roughly 47 times slower in this fixture. The two traced
measurements overlap in their samples, so the run cannot reliably isolate the
additional validation cost. These measurements are specific to this machine
and fixture, and are not full rating-run timings.

The validator checks event order, causal references, known event types and
tags, timing ratios, damage metadata and direct HP changes. It does not yet
certify the complete mechanic registry or status lifecycle. See the validation
audit for those remaining limitations.
