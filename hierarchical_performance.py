"""Versioned, win-rate-driven discovery and performance tests for Reborn."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, islice, product
import json
from pathlib import Path
import random
import sqlite3
from time import perf_counter

from battle_executor import default_workers
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from reborn.native_engine import CHARACTERS, PROFILES, SETS, STATS, Prepared, library
from runes import BASE_VALUES, Rune

ROOT = Path(__file__).resolve().parent
METHOD_VERSION = 4
DISCOVERY_BATTLES = 5
TIEBREAK_BATTLES = 5
TOP = 5
ROSTER = tuple(sorted(CHARACTERS))


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def versions():
    """Conservative engine fingerprint plus separately inspectable data versions."""
    from balance_parameters import CHARACTER_STATS, CHARACTER_TUNING, RUNE_TUNING
    import sys
    binary = ("twotone_reborn.dll" if sys.platform == "win32" else
              "libtwotone_reborn.dylib" if sys.platform == "darwin" else "libtwotone_reborn.so")
    source = {str(p.relative_to(ROOT)): file_hash(p) for p in sorted((ROOT / "reborn/src").glob("*.rs"))}
    source.update({p.name: file_hash(p) for p in
                   (Path(__file__), ROOT / "reborn/native_engine.py", ROOT / "runes.py",
                    ROOT / "rating_report.py", ROOT / "combat_data.py")})
    return {
        "method": METHOD_VERSION,
        "characters": {n: digest((CHARACTER_STATS[n], CHARACTER_TUNING[n])) for n in ROSTER},
        "runes": {n: digest(RUNE_TUNING[n]) for n in SETS},
        "mechanics": digest(source),
        "binary": file_hash(ROOT / "reborn/target/release" / binary),
        "encounters": digest(PHASE1_LINEUPS),
        "profiles": digest(PROFILES),
    }


@lru_cache(maxsize=1)
def reference_layout():
    return tuple(tuple(STATS[(i + j) % len(STATS)] for j in range(4)) for i in range(4))


def reference_team(name):
    pos = ROSTER.index(name)
    return tuple(sorted(ROSTER[(pos + i) % len(ROSTER)] for i in range(4)))


def builds():
    yield from ((s,) * 4 for s in SETS)
    yield from ((a, a, b, b) for a, b in combinations(SETS, 2))


@lru_cache(maxsize=32768)
def layout_totals(layout):
    total = [0] * len(STATS)
    for piece in layout:
        for stat, value in Rune("neutral", piece).bonuses().items():
            # Critical chance is stored in quarter points in Rust.
            total[STATS.index(stat)] += int(value * (4 if stat == "critical_chance" else 1))
    return tuple(total)


def stat_bonus(stat, units):
    """One unit is a 20% substat; a main stat is two units."""
    return BASE_VALUES[stat] * units / 5 if stat == "critical_chance" else BASE_VALUES[stat] * units // 5


@lru_cache(maxsize=4096)
def layout_for_amounts(amounts):
    """Construct one legal layout for totals, without simulating layouts."""
    if len(amounts) != len(STATS) or sum(amounts) != 20 or any(not 0 <= n <= 5 for n in amounts):
        return None
    for mains in combinations((i for i, n in enumerate(amounts) if n >= 2), 4):
        remaining = list(amounts)
        for i in mains:
            remaining[i] -= 2
        pieces = [[] for _ in mains]
        order = sorted(range(len(STATS)), key=lambda i: (-remaining[i], i))

        def fill(pos):
            if pos == len(order):
                return all(len(piece) == 3 for piece in pieces)
            stat = order[pos]
            eligible = [p for p, main in enumerate(mains) if main != stat and len(pieces[p]) < 3]
            for slots in combinations(eligible, remaining[stat]):
                for p in slots:
                    pieces[p].append(stat)
                if fill(pos + 1):
                    return True
                for p in slots:
                    pieces[p].pop()
            return False

        if fill(0):
            return tuple((STATS[main], *(STATS[i] for i in sorted(piece)))
                         for main, piece in zip(mains, pieces))
    return None


def recommend_allocations(measurements):
    """Rank legal totals using independent stat results as an additive estimate."""
    # Normalize to the same ten-battle scale when some probes needed a tiebreak.
    wins = {(r["candidate"]["stat"], r["candidate"]["units"]):
            r["wins"] * (DISCOVERY_BATTLES + TIEBREAK_BATTLES) // r["battles"]
            for r in measurements}
    # Keep only the best TOP partial allocations for each remaining budget.
    # No complete allocation is simulated during this calculation.
    states = {0: [(0, 0, ())]}
    for stat in STATS:
        next_states = defaultdict(list)
        for used, entries in states.items():
            for score, balance, amounts in entries:
                for n in range(min(5, 20 - used) + 1):
                    next_states[used + n].append(
                        (score - (wins[stat, n] - wins[stat, 0]), balance + n*n, (*amounts, n)))
        states = {used: sorted(entries)[:TOP] for used, entries in next_states.items()}
    plans = []
    for negative_score, _, amounts in states.get(20, ()):
        layout = layout_for_amounts(amounts)
        if layout is not None:
            plans.append({"candidate": {"layout": layout, "units": dict(zip(STATS, amounts)),
                                         "bonuses": {s: stat_bonus(s, n) for s, n in zip(STATS, amounts)}},
                          "estimated_score": -negative_score})
            if len(plans) == TOP:
                break
    return plans


def unit(name, sets=None, layout=None):
    if sets is None and layout is None:
        return name, (), ()
    if sets and sets[0] == "probe":
        return name, tuple(sets), ()
    return (name, tuple(sets or ("neutral",) * 4), tuple(layout or reference_layout()))


def configuration(team, subject=None, sets=None, layout=None, equipment=None):
    equipment = equipment or {}
    units = []
    for name in sorted(team):
        s, l = equipment.get(name, (None, None))
        if name == subject:
            s, l = sets, layout
        units.append(unit(name, s, l))
    return tuple(units)


def freeze_layout(layout):
    return tuple(tuple(piece) for piece in layout)


def schedule(count, start):
    """Matched seeds, encounters and policies for every candidate in a stage."""
    if count < 1 or start < 0 or start + count > 2**64:
        raise ValueError("Invalid seed schedule")
    contexts = list(product(sorted(PHASE1_LINEUPS), PROFILES))
    random.Random(5719).shuffle(contexts)
    return tuple((start + i, *contexts[i % len(contexts)]) for i in range(count))


def simulate_job(job):
    config, matches = job
    team = tuple(row[0] for row in config)
    probe = next(((i, sets[1], int(sets[2])) for i, (_, sets, _) in enumerate(config)
                  if sets and sets[0] == "probe"), None)
    gear = tuple(tuple(Rune(s, tuple(stats)) for s, stats in zip(sets, layout))
                 for _, sets, layout in config)
    groups = defaultdict(list)
    for seed, encounter, profile in matches:
        groups[encounter, profile].append(seed)
    wins = 0
    for (encounter, profile), seeds in groups.items():
        battle = Prepared(team, gear, PHASE1_LINEUPS[encounter], profile, probe=probe)
        try:
            wins += sum(battle.run(seeds))
        finally:
            battle.close()
    return wins


class Store:
    def __init__(self, path):
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path is not None else ":memory:", timeout=60)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS scores (key TEXT PRIMARY KEY, wins INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS stages (key TEXT PRIMARY KEY, manifest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS candidates (
          stage TEXT NOT NULL, label TEXT NOT NULL, wins INTEGER NOT NULL, battles INTEGER NOT NULL,
          PRIMARY KEY(stage, label)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS candidate_rank ON candidates(stage, wins DESC, label);
        CREATE TABLE IF NOT EXISTS plans (
          stage TEXT NOT NULL, rank INTEGER NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(stage, rank)) WITHOUT ROWID;
        """)
        self.hits = self.misses = self.stage_hits = 0
        self.requested_battles = self.executed_battles = self.reused_battles = 0

    def close(self):
        self.db.close()

    def rows(self, key, limit=TOP, offset=0):
        if self.db.execute("SELECT 1 FROM plans WHERE stage=? LIMIT 1", (key,)).fetchone():
            return [json.loads(row[0]) for row in self.db.execute(
                "SELECT payload FROM plans WHERE stage=? ORDER BY rank LIMIT ? OFFSET ?",
                (key, limit, offset))]
        return [{"candidate": json.loads(label), "wins": wins, "battles": battles,
                 "win_rate": round(100 * wins / battles, 2)}
                for label, wins, battles in self.db.execute(
                    "SELECT label,wins,battles FROM candidates WHERE stage=? "
                    "ORDER BY wins DESC,label LIMIT ? OFFSET ?", (key, limit, offset))]

    def manifest(self, key):
        row = self.db.execute("SELECT manifest FROM stages WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None


class Hierarchy:
    def __init__(self, store, workers=1, validation_battles=90, version=None):
        if workers < 1 or validation_battles < 1:
            raise ValueError("Workers and validation battles must be positive")
        self.store = store
        self.workers = workers
        self.validation_battles = validation_battles
        self.version = versions() if version is None else version
        self.pool = None

    def __enter__(self):
        if self.workers > 1:
            self.pool = ProcessPoolExecutor(self.workers)
        return self

    def __exit__(self, *args):
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)

    def stage(self, kind, name, dependencies, candidates, matches):
        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": dependencies, "schedule": matches, "top": TOP}
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            battles = saved["candidate_count"] * len(matches)
            self.store.requested_battles += battles
            self.store.reused_battles += battles
            return saved
        db = self.store.db
        schedule_key = digest((self.version, matches))
        count = represented = 0
        # Bound memory and commit the stage atomically. Failed stages are never published.
        with db:
            db.execute("DELETE FROM candidates WHERE stage=?", (key,))
            iterator = iter(candidates)
            while batch := list(islice(iterator, 64)):
                pending, inserts = {}, []
                for label, config in batch:
                    # Layout ordering is immaterial once combat bonuses and set strengths match.
                    identity = tuple((n, tuple(sorted(Counter(s).items())), layout_totals(tuple(l)))
                                     for n, s, l in config)
                    score_key = digest((schedule_key, identity))
                    row = db.execute("SELECT wins FROM scores WHERE key=?", (score_key,)).fetchone()
                    if row is not None:
                        self.store.hits += 1
                        inserts.append((key, encode(label), row[0], len(matches)))
                    else:
                        pending.setdefault(score_key, []).append((label, config))
                jobs = [(items[0][1], matches) for items in pending.values()]
                self.store.requested_battles += len(batch) * len(matches)
                self.store.executed_battles += len(jobs) * len(matches)
                self.store.reused_battles += (len(batch) - len(jobs)) * len(matches)
                results = (self.pool.map(simulate_job, jobs, chunksize=4) if self.pool
                           else map(simulate_job, jobs))
                for (score_key, items), wins in zip(pending.items(), results):
                    self.store.misses += 1
                    self.store.hits += len(items) - 1
                    db.execute("INSERT OR REPLACE INTO scores VALUES (?,?)", (score_key, wins))
                    inserts.extend((key, encode(label), wins, len(matches)) for label, _ in items)
                db.executemany("INSERT INTO candidates VALUES (?,?,?,?)", inserts)
                count += len(batch)
                represented += sum(label.get("equivalent_layouts", 1)
                                   if isinstance(label, dict) else 1 for label, _ in batch)
            manifest = json.loads(encode(manifest))
            manifest.update(key=key, candidate_count=count, represented_candidates=represented,
                            top=self.store.rows(key))
            db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def discovery_stage(self, kind, name, dependencies, candidates, stat_probes=False):
        candidates = list(candidates)
        initial = self.stage(kind + "_initial", name, dependencies, candidates, schedule(DISCOVERY_BATTLES, 0))
        rows = self.store.rows(initial["key"], len(candidates))
        groups = defaultdict(list)
        for row in rows:
            group = row["candidate"]["stat"] if stat_probes else None
            groups[group, row["wins"]].append(row)
        # Stats need all amounts for each stat. Other stages need ties that
        # affect the top-five shortlist or its ordering.
        positions = defaultdict(int)
        selected = set()
        for row in rows:
            group = row["candidate"]["stat"] if stat_probes else None
            tied = groups[group, row["wins"]]
            if len(tied) > 1 and (stat_probes or positions[group] < TOP):
                selected.update(encode(r["candidate"]) for r in tied)
            positions[group] += 1
        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": {"initial": initial["key"]}, "top": TOP,
                    "tiebreak_battles": TIEBREAK_BATTLES}
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            if "tiebreak" in saved["dependencies"]:
                tie = self.store.manifest(saved["dependencies"]["tiebreak"])
                battles = tie["candidate_count"] * TIEBREAK_BATTLES
                self.store.stage_hits += 1
                self.store.requested_battles += battles
                self.store.reused_battles += battles
            return saved
        extra = {}
        if selected:
            matches = schedule(DISCOVERY_BATTLES + TIEBREAK_BATTLES, 0)[DISCOVERY_BATTLES:]
            tie = self.stage(kind + "_tiebreak", name, {"initial": initial["key"]},
                             ((label, config) for label, config in candidates if encode(label) in selected),
                             matches)
            extra = {encode(r["candidate"]): r for r in self.store.rows(tie["key"], len(selected))}
            manifest["dependencies"]["tiebreak"] = tie["key"]
        for row in rows:
            tie = extra.get(encode(row["candidate"]))
            row.update(initial_wins=row["wins"], initial_battles=row["battles"],
                       tiebreak_wins=tie["wins"] if tie else 0,
                       tiebreak_battles=tie["battles"] if tie else 0)
            if tie:
                row["wins"] += tie["wins"]
                row["battles"] += tie["battles"]
                row["win_rate"] = round(100 * row["wins"] / row["battles"], 2)
        # Preserve the initial ranking across groups and resolve each tie
        # with the additional matched battles.
        rows.sort(key=lambda r: (-r["initial_wins"], -r["wins"], encode(r["candidate"])))
        manifest.update(key=key, candidate_count=len(rows), top=rows[:TOP])
        with self.store.db:
            self.store.db.executemany("INSERT INTO plans VALUES (?,?,?)",
                                      ((key, i, encode(row)) for i, row in enumerate(rows)))
            self.store.db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def stat_discovery(self, name, team):
        def probes():
            for stat in STATS:
                for units in range(6):
                    label = {"stat": stat, "units": units, "bonus": stat_bonus(stat, units)}
                    config = (configuration(team, name, ("probe", stat, str(units)))
                              if units else configuration(team))
                    yield label, config

        probe = self.discovery_stage("stat_amounts", name, {"reference_team": team, "equipment": "none"},
                                     probes(), stat_probes=True)
        manifest = {"kind": "stats", "character": name, "versions": self.version,
                    "dependencies": {"stat_amounts": probe["key"]}, "top": TOP}
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            return saved
        measurements = self.store.rows(probe["key"], len(STATS) * 6)
        plans = recommend_allocations(measurements)
        stat_recommendations = {}
        for stat in STATS:
            rows = [r for r in measurements if r["candidate"]["stat"] == stat]
            best_rate = max(r["wins"] / r["battles"] for r in rows)
            best_rows = [r for r in rows if r["wins"] / r["battles"] == best_rate]
            best = best_rows[0]
            stat_recommendations[stat] = {
                "best_units": sorted(r["candidate"]["units"] for r in best_rows),
                "wins": best["wins"], "battles": best["battles"], "win_rate": best["win_rate"],
            }
        manifest.update(key=key, candidate_count=len(plans), top=plans,
                        stat_amount_results=measurements,
                        stat_recommendations=stat_recommendations,
                        ranking_method="sum of isolated win-count differences from zero; ties favor balanced totals",
                        validation="Combined allocations are estimated here and tested in character performance.")
        with self.store.db:
            self.store.db.executemany("INSERT INTO plans VALUES (?,?,?)",
                                      ((key, i, encode(plan)) for i, plan in enumerate(plans)))
            self.store.db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def discover(self, kind, name):
        if name not in ROSTER:
            raise ValueError("Unknown character")
        team = reference_team(name)
        if kind == "stats":
            return self.stat_discovery(name, team)
        def candidates():
            if kind == "teammates":
                for others in combinations((n for n in ROSTER if n != name), 3):
                    t = tuple(sorted((name, *others)))
                    yield t, configuration(t)
            elif kind == "runes":
                for sets in builds():
                    yield sets, configuration(team, name, sets=sets)
            else:
                raise ValueError("Unknown discovery test")
        return self.discovery_stage(kind, name, {"reference_team": team, "reference_layout": reference_layout(),
                                      "set_bonuses": "disabled except subject in rune discovery"}, candidates())

    def discovery_lists(self, names=ROSTER):
        return {name: {kind: self.discover(kind, name)
                       for kind in ("teammates", "runes", "stats")} for name in names}

    @staticmethod
    def choices(lists, name, kind):
        return [r["candidate"] for r in lists[name][kind]["top"]]

    def equipped(self, lists, name):
        sets = self.choices(lists, name, "runes")[0]
        layout = freeze_layout(self.choices(lists, name, "stats")[0]["layout"])
        return tuple(sets), layout

    def performance(self, kind, name, lists):
        deps = {n: {k: v["key"] for k, v in rows.items()} for n, rows in lists.items()}
        teams = self.choices(lists, name, "teammates")
        stats = self.choices(lists, name, "stats")
        sets = self.choices(lists, name, "runes")
        def candidates():
            if kind == "character":
                options = product(teams, sets, stats)
            elif kind == "rune":
                # Compare every legal set on the same top-five teams and best stat layout.
                options = product(teams, builds(), stats[:1])
            else:
                raise ValueError("Unknown performance test")
            for t, s, stat in options:
                allies = {n: self.equipped(lists, n) for n in t if n != name}
                layout = freeze_layout(stat["layout"])
                label = {"team": t, "sets": s, "layout": layout}
                yield label, configuration(t, name, s, layout, allies)
        return self.stage(kind, name, deps, candidates(), schedule(self.validation_battles, 10000))

    def complete(self, names=ROSTER, mode="complete"):
        before = (self.store.stage_hits, self.store.hits, self.store.misses,
                  self.store.requested_battles, self.store.executed_battles, self.store.reused_battles)
        names = tuple(names)
        lists = self.discovery_lists(names)
        # Only the selected teams need companion equipment when reporting a subset.
        companions = {member for n in names for team in self.choices(lists, n, "teammates")
                      for member in team}
        for name in sorted(companions - lists.keys()):
            lists[name] = {kind: self.discover(kind, name) for kind in ("runes", "stats")}
        report = {"version": self.version, "discovery": lists, "character": {}, "rune": {}}
        for name in names:
            for kind in ("character", "rune"):
                if mode in ("complete", kind):
                    report[kind][name] = self.performance(kind, name, lists)
        if report["character"]:
            rows = [{"character": n, **manifest["top"][0]}
                    for n, manifest in report["character"].items()]
            report["character_rankings"] = sorted(rows, key=lambda r: (-r["win_rate"], r["character"]))
        if report["rune"]:
            totals = defaultdict(lambda: [0, 0])
            for manifest in report["rune"].values():
                for row in self.store.rows(manifest["key"], manifest["candidate_count"]):
                    key = tuple(row["candidate"]["sets"])
                    totals[key][0] += row["wins"]
                    totals[key][1] += row["battles"]
            report["rune_rankings"] = sorted(
                ({"sets": sets, "wins": w, "battles": b, "win_rate": round(100*w/b, 2)}
                 for sets, (w, b) in totals.items()),
                key=lambda r: (-r["win_rate"], r["sets"]))
        after = (self.store.stage_hits, self.store.hits, self.store.misses,
                 self.store.requested_battles, self.store.executed_battles, self.store.reused_battles)
        counts = [a - b for a, b in zip(after, before)]
        report["reuse"] = {"stage_hits": counts[0], "battle_hits": counts[1],
                           "battle_batches_executed": counts[2],
                           "requested_battles": counts[3],
                           "executed_battles": counts[4],
                           "reused_battles": counts[5],
                           "failed_battles": 0}
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", nargs="?", default="complete",
                        choices=("complete", "character", "rune", "teammates", "runes", "stats", "results"))
    parser.add_argument("--name", choices=ROSTER, help="Limit the report to one character")
    parser.add_argument("--workers", type=int, default=default_workers())
    parser.add_argument("--validation-battles", type=int, default=90)
    parser.add_argument("--cache-path", type=Path, default=ROOT / ".cache/hierarchy.sqlite3")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--key", help="Stage key for paginated results")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    if args.workers < 1 or args.validation_battles < 1 or args.offset < 0 or args.limit < 1:
        parser.error("Workers, battles and limit must be positive; offset must be nonnegative")
    if args.test == "results" and (not args.key or args.no_cache):
        parser.error("results requires --key and a persistent cache")
    start = perf_counter()
    store = Store(None if args.no_cache else args.cache_path)
    try:
        if args.test == "results":
            result = {"manifest": store.manifest(args.key),
                      "rows": store.rows(args.key, args.limit, args.offset)}
        else:
            library()  # Fail early on missing or incompatible release library.
            with Hierarchy(store, args.workers, args.validation_battles) as hierarchy:
                if args.test in ("teammates", "runes", "stats"):
                    result = {n: hierarchy.discover(args.test, n) for n in ((args.name,) if args.name else ROSTER)}
                else:
                    result = hierarchy.complete((args.name,) if args.name else ROSTER, args.test)
            result["elapsed_seconds"] = round(perf_counter() - start, 3)
        content = json.dumps(result, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(content)
        else:
            print(content)
    finally:
        store.close()


if __name__ == "__main__":
    main()
