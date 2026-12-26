# Full performance profile

Fresh in-memory runs used the current 7 teams, 5 rune builds, 3 stat allocations,
20 discovery battles and 90 validation battles per configuration. No combat rules
or selection settings were changed for this profile.

## Worker timings

| Workers | Wall time | Stat discovery | Character validation | Rune validation |
|---:|---:|---:|---:|---:|
| 1 | 41.473 s | 15.491 s | 2.945 s | 18.691 s |
| 4 | 32.870 s | 10.553 s | 2.181 s | 14.194 s |
| 8 | 43.202 s | 14.467 s | 2.881 s | 18.674 s |

Each is one run on this host. Repeat before choosing a permanent worker default.
The eight-worker run executed 1,253,740 battles with zero failures. Its sampled
summed process-tree RSS peaked at 251.74 MiB. Shared memory may be counted more
than once. The resource monitor adds a small amount of overhead.

## CPU observations

A separate single-worker cProfile run took 45.995 seconds with profiling enabled.
Native evaluation accounted for 31.941 seconds of that run. JSON encoding
accounted for 4.099 seconds cumulatively, and SQLite writes and queries also
contributed. These cumulative timings can overlap.

A separate native instruction-pointer sample of the Soul reference team
(100,000 battles) attributed 12.21% of Rust samples to resolve_targets,
9.05% to Battle::run, and 30.11% to timing functions collectively. This is a
single reference matchup, so it is not representative of every character.
Sampling uses nearest symbols and is approximate.

## Next experiments

- Repeat worker counts in alternating order to determine whether four workers
  consistently help on this host.
- Reduce repeated JSON encoding and SQLite operations while verifying identical
  candidate identities and scores.
- Batch more native evaluations per call where configurations allow it.
- Profile timing arithmetic across multiple real teams before changing it.
- Recheck identical battle results and trace parity after any optimization.

## Reproduce

```sh
python3 reborn/rust_toolchain.py run -- cargo build --release --offline --manifest-path reborn/Cargo.toml
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_shortlists.py --seeds 20 --workers 4
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_shortlists.py --seeds 20 --workers 1 --profile /tmp/twotone.prof
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_native.py --seeds 100000 --output /tmp/twotone-native.json
```

## Optimization follow-up

Discovery now uses the database's existing win-rate ordering and avoids
re-encoding every stat candidate while selecting tied representatives. All
candidates in a discovery stage have the same battle count. Database labels
are unique and use canonical JSON ordering.

For 2,247 synthetic stat candidates, 30 shortlist calls took 1.989 seconds
with sorting and 0.054 seconds with the presorted path. The latter excludes
the SQL ordering already performed by the stage. Both returned identical lists.

Four alternating cold full runs with four workers averaged 33.377 seconds
before and 34.049 seconds after. This sample showed no end-to-end speedup.
The fresh report matched all character rankings, rune rankings and discovery
shortlists. Experimental timing arithmetic and native preparation changes were
discarded after trials showed no reliable speedup.
