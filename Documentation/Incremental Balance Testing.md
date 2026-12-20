# Incremental balance testing

Run the normal full benchmark to reuse its SQLite battle cache.

```bash
python phase1_balance_benchmark.py --workers 8
```

The default cache is `.cache/equal-stat-shortlist.sqlite3`. Use `--cache-path` to choose another location. The first run with the scoped cache format starts cold. Later runs reuse results for unchanged teams, loadouts, encounters, profiles and seeds.

The shortlist reads cached results in batches and sends missing battles to
workers grouped by loadout. The parent process writes results in batches.
Selection and scoring retain their separate seeds and the same battle rules.
Combat code changes invalidate prior cached battles, so the first run after
this optimization may take longer.

## Editing balance values

Edit the relevant row in `balance_parameters.py` for supported character stats, ability values and Rune values. Multipliers ending in `_quarters` use quarter units, so 5 means 1.25×. Percentages use whole numbers.

The cache includes the tuning rows for every character and equipped Rune in each battle. Changing Thorns Reflect, for example, reruns loadouts containing Thorns. Changing Soul's stats or a listed ability value reruns teams containing Soul. Selection and scoring are recalculated from the resulting battles, including any newly selected loadouts.

## Safety

Shared engine code, enemy behavior, action policies and other source changes invalidate the broader cache. Numeric values still embedded in code also require this broader invalidation. The tuning file must contain only the supported literal dictionaries. Unrecognized code falls back to whole-file fingerprinting.

Keep the cache between runs. Use `--no-cache` to verify a result independently or to deliberately simulate every battle again.

## Benchmark execution

Win-rate battles reuse immutable enemy specifications and prepared permanent
Rune effects. Each battle still creates its own mutable unit state and
independent seeded random streams. The win-rate path retains action, damage
and chance events needed by combat, and omits other diagnostic payloads.
Detailed event requests retain the complete event log.

The benchmark continues to use the same formations, action profiles,
selection and scoring seeds, and combat mechanics. The regression suite
compares the compact path with the full event path, including final state.

The shortlist also reuses battles when the complete equipped combat specs,
encounter, action profile and seed match. Candidate labels and report entries
remain separate. Allocation rotations are included when resolving specs.
Worker batches are bounded and ordered using observed CPU time per encounter
and profile after the selection phase. Timing affects scheduling only.

Formation plans are cached alongside battle results and invalidated by source
and solver version changes. The first run after a source change rebuilds the
plan. Cache keys for individual battles retain their existing format.

## Faster cold runs

Benchmark commands prefer the native arithmetic kernels and build them on
first use when a C compiler and setuptools are available. If building fails,
the command continues with the Python engine. To build manually or calibrate
worker scheduling, run

```bash
python phase1_balance_benchmark.py --autotune
python setup_fast.py build_ext --inplace
```

On systems where Python is configured for an unavailable compiler, select
an installed compiler with `CC`, for example `CC=gcc` on Linux.
Set `TWOTONE_DISABLE_NATIVE=1` to use the Python reference. Native code and
binary changes invalidate cached results.
Use `--python-only` to skip automatic building for a benchmark run.

`--autotune` times identical pilot workloads to choose a worker count and
batch size. An explicit `--workers` limits the search. Calibration costs extra
time and does not contribute to ratings. Use the regular command for short
or already-cached runs.

