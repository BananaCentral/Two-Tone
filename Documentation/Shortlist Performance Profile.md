# Shortlist performance profile

Fresh Reborn runs used nine workers and 90 validation battles per configuration.
Each variant ran once without cProfile, with stage wall timers enabled.
The result cache was in memory and started empty. Timings include coordinator
and worker shutdown. Host load and scheduling can change elapsed times.

| Teams / runes / stats | Discovery seeds | Wall time | Battles executed |
|---|---:|---:|---:|
| 9 / 7 / 5 | 25 | 20.87 s | 2,235,020 |
| 7 / 5 / 3 | 25 | 12.75 s | 1,381,010 |
| 9 / 7 / 5 | 20 | 20.56 s | 2,107,750 |
| 7 / 5 / 3 | 20 | 12.55 s | 1,253,560 |

## Stage wall times

| Stage | 9 / 7 / 5, 25 seeds | 7 / 5 / 3, 25 seeds |
|---|---:|---:|
| Rune validation | 10.06 s | 4.91 s |
| Stat discovery | 5.51 s | 4.87 s |
| Character validation | 2.23 s | 0.81 s |
| Team and rune discovery | 0.39 s | 0.33 s |

The full cProfile runs also showed the coordinator waiting on worker results.
Those instrumented runs took 22.87 s and 16.08 s respectively. They include
profiler overhead and should be compared separately from the table above.

Shorter lists reduce character configurations from 315 to 105 and rune
configurations from 1,620 to 756 per character. Reducing discovery seeds alone
leaves validation work unchanged. Single-run differences of a few tenths of a
second are not evidence of a reliable speedup.

## Reproduce

Build the release library, then run from the repository root.

```sh
python3 reborn/rust_toolchain.py run -- cargo build --release --manifest-path reborn/Cargo.toml --offline --lib
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_shortlists.py --shortlist current --seeds 25
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_shortlists.py --shortlist reduced --seeds 25
python3 reborn/rust_toolchain.py run -- python3 reborn/profiling/profile_shortlists.py --shortlist current --seeds 20
```

Pass `--profile /tmp/twotone.prof` to capture coordinator cProfile data.
Worker execution is reflected in stage wall times, not a worker CPU profile.
