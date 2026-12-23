"""Versioned, win-rate-driven discovery and performance tests for Reborn."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, islice, permutations, product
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
METHOD_VERSION = 11
DISCOVERY_BATTLES = 20
TIEBREAK_BATTLES = 5
REFERENCE_FORMATIONS = {
    "generic_1x": ("generic",) * 4,
    "generic_1_25x": ("generic_1_25",) * 4,
    "generic_1_5x": ("generic_1_5",) * 4,
}
TOP = 5
STAT_TOP = 3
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


def stat_allocations():
    """One legal Rune layout per distinct complete stat allocation."""
    for amounts in product(range(6), repeat=len(STATS)):
        if sum(amounts) != 20:
            continue
        layout = layout_for_amounts(amounts)
        if layout is not None:
            yield {"layout": layout, "units": dict(zip(STATS, amounts)),
                   "bonuses": {s: stat_bonus(s, n) for s, n in zip(STATS, amounts)}}, layout


def unit(name, sets=None, layout=None):
    if sets is None and layout is None:
        return name, (), ()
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


def reference_configuration(team, subject, sets=None, layout=None):
    """Keep the subject in the same position in every discovery battle."""
    units = configuration(team, subject, sets, layout)
    return tuple(sorted(units, key=lambda unit: (unit[0] != subject, unit[0])))


def freeze_layout(layout):
    return tuple(tuple(piece) for piece in layout)


def schedule(count, start, reference=False):
    """Matched seeds, encounters and policies for every candidate in a stage."""
    if count < 1 or start < 0 or start + count > 2**64:
        raise ValueError("Invalid seed schedule")
    if reference:
        # Cover every scale/policy pairing in nine battles. Rotate evenly
        # across scales and policies as the sample grows.
        formations = tuple(REFERENCE_FORMATIONS)
        return tuple((start + i, formations[(start + i) % 3],
                      PROFILES[((start + i) + (start + i) // 3) % 3])
                     for i in range(count))
    contexts = list(product(sorted(PHASE1_LINEUPS), PROFILES))
    random.Random(5719).shuffle(contexts)
    return tuple((start + i, *contexts[i % len(contexts)]) for i in range(count))


@lru_cache(maxsize=128)
def balanced_orders(config):
    """Six circular orders, each rotated through all four formation slots."""
    if len(config) != 4:
        raise ValueError("Balanced teammate discovery requires four allies")
    canonical = tuple(sorted(config, key=lambda row: row[0]))
    orders = []
    for tail in permutations(canonical[1:]):
        circle = (canonical[0], *tail)
        orders.extend(circle[i:] + circle[:i] for i in range(4))
    return tuple(orders)


def simulate_job(job):
    config, matches = job[:2]
    rotate = len(job) == 3 and job[2]
    orders = balanced_orders(config) if rotate else None
    groups = defaultdict(list)
    for seed, encounter, profile in matches:
        order = orders[seed % len(orders)] if orders else config
        groups[order, encounter, profile].append(seed)
    wins = 0
    inputs = {}
    for (order, encounter, profile), seeds in groups.items():
        if order not in inputs:
            team = tuple(row[0] for row in order)
            gear = tuple(tuple(Rune(s, tuple(stats)) for s, stats in zip(sets, layout))
                         for _, sets, layout in order)
            inputs[order] = team, gear
        team, gear = inputs[order]
        enemies = (REFERENCE_FORMATIONS[encounter] if encounter in REFERENCE_FORMATIONS
                   else PHASE1_LINEUPS[encounter])
        battle = Prepared(team, gear, enemies, profile)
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

    def stage(self, kind, name, dependencies, candidates, matches, rotate_allies=False):
        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": dependencies, "schedule": matches, "top": TOP}
        if rotate_allies:
            manifest["formation_order"] = "balanced_slots_v1"
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            battles = saved["candidate_count"] * len(matches)
            self.store.requested_battles += battles
            self.store.reused_battles += battles
            return saved
        db = self.store.db
        schedule_key = (digest((self.version, matches, "balanced_slots_v1")) if rotate_allies
                        else digest((self.version, matches)))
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
                jobs = [(items[0][1], matches, True) if rotate_allies else (items[0][1], matches)
                        for items in pending.values()]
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

    def discovery_stage(self, kind, name, dependencies, candidates, limit=TOP, baseline=None,
                        rotate_allies=False):
        candidates = list(candidates)
        initial = self.stage(kind + "_initial", name, dependencies, candidates,
                             schedule(DISCOVERY_BATTLES, 0, reference=True), rotate_allies)
        rows = self.store.rows(initial["key"], len(candidates))
        groups = defaultdict(list)
        for row in rows:
            groups[row["wins"]].append(row)
        # Extend every tied group that affects shortlist positions.
        position = 0
        selected = set()
        for row in rows:
            tied = groups[row["wins"]]
            if len(tied) > 1 and position < limit:
                selected.update(encode(r["candidate"]) for r in tied)
            position += 1
        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": {"initial": initial["key"]}, "top": limit,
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
            matches = schedule(DISCOVERY_BATTLES + TIEBREAK_BATTLES, 0, reference=True)[DISCOVERY_BATTLES:]
            tie = self.stage(kind + "_tiebreak", name, {"initial": initial["key"]},
                             ((label, config) for label, config in candidates if encode(label) in selected),
                             matches, rotate_allies)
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
            if baseline:
                reference = baseline["initial_wins"] + (baseline["tiebreak_wins"] if tie else 0)
                row["reference_wins"] = reference
                row["win_rate_delta"] = round(100 * (row["wins"] - reference) / row["battles"], 2)
        # Preserve the initial ranking across groups and resolve each tie
        # with the additional matched battles.
        rows.sort(key=lambda r: (-r["initial_wins"], -r["wins"], encode(r["candidate"])))
        manifest.update(key=key, candidate_count=len(rows), top=rows[:limit])
        if baseline:
            manifest["reference"] = baseline
        with self.store.db:
            self.store.db.executemany("INSERT INTO plans VALUES (?,?,?)",
                                      ((key, i, encode(row)) for i, row in enumerate(rows)))
            self.store.db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def contextual_discovery(self, kind, name, candidates, configure, limit):
        """Compare each candidate on the same discovered teams, with fixed weights."""
        teammates = self.discover("teammates", name)
        teams = [tuple(row["candidate"]) for row in teammates["top"]]
        candidates = list(candidates)
        initial = []
        for team in teams:
            stage = self.stage(kind + "_team_initial", name,
                {"teammates": teammates["key"], "team": team, "reference_layout": reference_layout()},
                ((label, configure(team, value)) for label, value in candidates),
                schedule(DISCOVERY_BATTLES, 0, reference=True))
            initial.append(stage["key"])

        rows = {}
        for team, key in zip(teams, initial):
            for result in self.store.rows(key, len(candidates)):
                label = result["candidate"]
                row = rows.setdefault(encode(label), {"candidate": label, "wins": 0, "battles": 0,
                                                       "context_results": []})
                row["wins"] += result["wins"]
                row["battles"] += result["battles"]
                row["context_results"].append({"team": team, "wins": result["wins"],
                                               "battles": result["battles"]})
        ordered = sorted(rows.values(), key=lambda r: (-r["wins"], encode(r["candidate"])))
        groups = defaultdict(list)
        for row in ordered:
            groups[row["wins"]].append(row)
        selected = set()
        for row in ordered[:limit]:
            if len(groups[row["wins"]]) > 1:
                selected.update(encode(r["candidate"]) for r in groups[row["wins"]])
        for row in ordered:
            row.update(initial_wins=row["wins"], initial_battles=row["battles"],
                       tiebreak_wins=0, tiebreak_battles=0)

        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": {"teammates": teammates["key"], "initial": initial},
                    "top": limit, "tiebreak_battles": TIEBREAK_BATTLES}
        if selected:
            matches = schedule(DISCOVERY_BATTLES + TIEBREAK_BATTLES, 0, reference=True)[DISCOVERY_BATTLES:]
            tie_keys = []
            for team in teams:
                stage = self.stage(kind + "_team_tiebreak", name,
                    {"teammates": teammates["key"], "team": team, "initial": initial},
                    ((label, configure(team, value)) for label, value in candidates if encode(label) in selected),
                    matches)
                tie_keys.append(stage["key"])
                for result in self.store.rows(stage["key"], len(selected)):
                    row = rows[encode(result["candidate"])]
                    context = row["context_results"][teams.index(team)]
                    row["wins"] += result["wins"]
                    row["battles"] += result["battles"]
                    row["tiebreak_wins"] += result["wins"]
                    row["tiebreak_battles"] += result["battles"]
                    context["wins"] += result["wins"]
                    context["battles"] += result["battles"]
            manifest["dependencies"]["tiebreak"] = tie_keys
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            return saved
        # All members of a tied group receive the same additional sample.
        # Keep the initial ordering between groups, as in teammate discovery.
        for row in ordered:
            row["win_rate"] = round(100 * row["wins"] / row["battles"], 2)
        ordered.sort(key=lambda r: (-r["initial_wins"], -r["wins"], encode(r["candidate"])))
        manifest.update(key=key, candidate_count=len(ordered), top=ordered[:limit], teams=teams,
                        ranking_method="equal-weight team wins; initial score then tie-break score")
        manifest = json.loads(encode(manifest))
        with self.store.db:
            self.store.db.executemany("INSERT INTO plans VALUES (?,?,?)",
                                      ((key, i, encode(row)) for i, row in enumerate(ordered)))
            self.store.db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def discover(self, kind, name):
        if name not in ROSTER:
            raise ValueError("Unknown character")
        if kind == "stats":
            return self.contextual_discovery("stats", name, stat_allocations(),
                lambda team, layout: reference_configuration(team, name, layout=layout), STAT_TOP)
        if kind == "runes":
            return self.contextual_discovery("runes", name, ((s, s) for s in builds()),
                lambda team, sets: reference_configuration(team, name, sets=sets), TOP)
        if kind != "teammates":
            raise ValueError("Unknown discovery test")
        reference_config = reference_configuration((name, "generic", "generic", "generic"), name)
        reference_dependencies = {"unit": "shared baseline", "team": "subject plus three generic allies",
                                  "formations": REFERENCE_FORMATIONS}
        initial = self.stage("teammates_reference_initial", name, reference_dependencies,
                             [("reference", reference_config)], schedule(DISCOVERY_BATTLES, 0, reference=True), True)
        extra = self.stage("teammates_reference_tiebreak", name, {"initial": initial["key"]},
                           [("reference", reference_config)],
                           schedule(DISCOVERY_BATTLES + TIEBREAK_BATTLES, 0, reference=True)[DISCOVERY_BATTLES:], True)
        baseline = {"initial_wins": initial["top"][0]["wins"], "initial_battles": DISCOVERY_BATTLES,
                    "tiebreak_wins": extra["top"][0]["wins"], "tiebreak_battles": TIEBREAK_BATTLES,
                    "keys": [initial["key"], extra["key"]]}
        def candidates():
            for others in combinations((n for n in ROSTER if n != name), 3):
                t = tuple(sorted((name, *others)))
                yield t, configuration(t)
        return self.discovery_stage(kind, name, {"equipment": "none", "reference": baseline["keys"],
                                               "formation_order": "balanced_slots_v1"},
                                    candidates(), baseline=baseline, rotate_allies=True)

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
