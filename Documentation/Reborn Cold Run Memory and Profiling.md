# Reborn cold run memory and profiling

## Coordinator changes

Rust cold runs now aggregate wins in bounded batches. Workers return counts instead of individual battle outcomes, and the coordinator keeps at most 32 submitted batches outstanding. Equivalent equipped configurations share results for the same encounter, policy and seeds. Python and cached runs retain their existing execution paths.

The 100-seed report matched the previous report in every result field. The historical elapsed times were 10.603 s and 6.310 s with eight workers. These are separate runs and host load can affect the comparison.

## Damage experiments

A 100-seed serial native profile attributed 13.08% of sampled Rust frames to `Battle::resolve_targets`, the largest named function. The sampling method assigns instruction pointers to the nearest text symbol, so inlining and sampling affect attribution.

Two experimental changes passed the outcome comparison but were slower in the matched fixture. Passing only defense values took 3.1718 s versus 3.0805 s baseline at the median over five alternating trials. Combining that change with skipped identity rounding took 3.5675 s versus 3.1667 s baseline over three trials. Each trial covered 405,000 battles. Both changes were discarded. See `Reports/reborn-damage-comparison.json`.

## 1,000-seed cold run

Eight workers, 1,024 battles per batch, no cache. The run completed in 43.056 s inside the rating program and 43.559 s including startup and report writing. It requested 28,080,000 battles, executed 27,472,500 and shared 607,500 results across equivalent configurations.

Peak sampled summed process-tree RSS was 776.14 MiB at 0.2-second intervals. Shared pages can be counted more than once. The measurement excludes the monitor process.

The complete character and rune results are in `Reports/reborn-phase1-cold-1000-seeds.json.gz`. Resource measurements are in `Reports/reborn-cold-1000-resources.json`.

## Reproduce

Build the release library first, then run

```sh
cargo build --release --offline --manifest-path reborn/Cargo.toml --lib
python3 reborn/profiling/profile_native.py --seeds 100 --output Reports/reborn-native-profile-current-100.json
python3 reborn/profiling/measure_run.py --output Reports/reborn-cold-1000-resources.json -- python3 reborn/run_rating.py --workers 8 --seeds 1000 --output Reports/reborn-phase1-cold-1000-seeds.json.gz
```

The native sampler and process-tree memory monitor require Linux. The damage comparison requires a separate baseline release library.
