"""Versioned, win-rate-driven discovery and performance tests for Reborn."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, islice, permutations, product
import json
from pathlib import Path
import random
import sqlite3
from time import perf_counter

from battle_executor import default_workers
from benchmark_config import PHASE1_LINEUPS
from reborn.native_engine import CHARACTERS, PROFILES, SETS, STATS, BatchPlan, Prepared, PreparedAllies, library
from runes import BASE_VALUES, Rune

ROOT = Path(__file__).resolve().parent
METHOD_VERSION = 44
DISCOVERY_BATTLES = 20
# Higher-strength tiers use smaller formations.
REFERENCE_FORMATIONS = {
    "generic_1x": ("generic",) * 5,
    "generic_1_5x": ("generic_1_5",) * 4,
    "generic_2x": ("generic_2",) * 3,
}
TEAMMATE_FORMATIONS = {
    "generic_1x": ("generic",) * 5,
    "generic_1_25x": ("generic_1_25",) * 4,
    "generic_1_5x_small": ("generic_1_5",) * 3,
}
RUNE_DISCOVERY_FORMATIONS = TEAMMATE_FORMATIONS
PERFORMANCE_FORMATIONS = {
    "generic_2x_performance": ("generic_2",) * 5,
    "generic_2_25x": ("generic_2_25",) * 4,
    "generic_2_5x": ("generic_2_5",) * 3,
}
GENERIC_FORMATIONS = REFERENCE_FORMATIONS | TEAMMATE_FORMATIONS | PERFORMANCE_FORMATIONS
TOP = 5
TEAM_TOP = 7
RUNE_TOP = 5
STAT_TOP = 3
CHARACTER_STAT_TOP = 3
# Tie diversification only. All legal allocations are still tested and ranked.
STAT_TIE_DIVERSITY_STATS = {
    "aurora": ("hp", "physical_defense", "magical_defense", "speed"),
}
ROSTER = tuple(sorted(CHARACTERS))


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def win_rate_order(row):
    """Rank by the measured fraction before rounding for display."""
    return (-row["wins"] / row["battles"], encode(row.get("candidate", row.get("sets", ()))))


def average_selected_teams(rows):
    """Give each selected team equal weight across its tested builds."""
    totals = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        team = tuple(row["candidate"]["team"])
        totals[team][0] += row["wins"]
        totals[team][1] += row["battles"]
        totals[team][2] += 1
    if not totals:
        raise ValueError("Character scoring requires at least one selected team")
    rate = sum((Fraction(w, b) for w, b, _ in totals.values()), Fraction()) / len(totals)
    teams = [{"team": list(t), "wins": w, "battles": b, "configurations": n,
              "win_rate": round(100 * w / b, 2)}
             for t, (w, b, n) in sorted(totals.items())]
    return {"wins": sum(w for w, _, _ in totals.values()),
            "battles": sum(b for _, b, _ in totals.values()),
            "win_rate": round(float(100 * rate), 2), "teams": teams,
            "team_count": len(teams)}


def team_average_order(row):
    rate = sum((Fraction(t["wins"], t["battles"]) for t in row["teams"]), Fraction()) / row["team_count"]
    return -rate, row["character"]


def shortlist_stat_ties(rows, limit, distance_stats=STATS, *, presorted=False):
    """Spread equal-win allocations across stat distributions without changing scores."""
    ordered = rows if presorted else sorted(rows, key=win_rate_order)
    selected = []
    groups = []
    i = 0
    while i < len(ordered) and len(selected) < limit:
        end = i + 1
        while end < len(ordered) and ordered[end]["wins"] == ordered[i]["wins"]:
            end += 1
        group = ordered[i:end]
        slots = min(limit - len(selected), len(group))
        groups.append({"wins": group[0]["wins"], "battles": group[0]["battles"],
                       "rank": i + 1, "count": len(group), "shortlisted": slots})
        if slots == len(group):
            selected.extend(group)
        else:
            # Distances use allocation units, so each stat has the same budget scale.
            # This only chooses representatives within an equal-win group.
            remaining = list(group)
            while slots:
                def distance(row):
                    units = row["candidate"]["units"]
                    return min((sum(abs(units[s] - other["candidate"]["units"][s])
                                    for s in distance_stats) for other in selected), default=0)
                best = max(range(len(remaining)), key=lambda j: distance(remaining[j]))
                selected.append(remaining.pop(best))
                slots -= 1
        i = end
    if presorted:
        # Database candidates have unique labels and selected rows retain identity.
        chosen = {id(r) for r in selected}
        return selected + [r for r in ordered if id(r) not in chosen], groups
    chosen = {encode(r["candidate"]) for r in selected}
    return selected + [r for r in ordered if encode(r["candidate"]) not in chosen], groups


def rank_rune_builds(rows_by_character):
    """Pool matched validation contexts and rank wearers for each build."""
    totals = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for name, rows in rows_by_character.items():
        for row in rows:
            sets = tuple(row["candidate"]["sets"])
            totals[sets][name][0] += row["wins"]
            totals[sets][name][1] += row["battles"]
    rankings = []
    for sets, by_wearer in totals.items():
        wearers = sorted(
            ({"character": name, "wins": w, "battles": b, "win_rate": round(100*w/b, 2)}
             for name, (w, b) in by_wearer.items()),
            key=lambda r: (-r["wins"] / r["battles"], r["character"]))
        best = wearers[0]
        best_wearers = [w["character"] for w in wearers
                        if w["wins"] * best["battles"] == best["wins"] * w["battles"]]
        wins = sum(w["wins"] for w in wearers)
        battles = sum(w["battles"] for w in wearers)
        rankings.append({"sets": sets, "wins": wins, "battles": battles,
                         "win_rate": round(100*wins/battles, 2),
                         "best_wearers": best_wearers, "wearers": wearers})
    return sorted(rankings, key=win_rate_order)


def rune_averages_by_character(rankings):
    """Report every build's pooled win rate for each tested wearer."""
    by_character = defaultdict(list)
    for build in rankings:
        for wearer in build["wearers"]:
            by_character[wearer["character"]].append({
                "sets": build["sets"], "wins": wearer["wins"],
                "battles": wearer["battles"], "win_rate": wearer["win_rate"],
            })
    return {name: sorted(rows, key=win_rate_order)
            for name, rows in sorted(by_character.items())}


def best_runes_by_character(rankings):
    """Select full or mixed builds using each wearer's pooled validation results."""
    best = {}
    for build in rankings:
        for wearer in build["wearers"]:
            name = wearer["character"]
            wins, battles = wearer["wins"], wearer["battles"]
            current = best.get(name)
            if current is None or wins * current[1] > current[0] * battles:
                best[name] = (wins, battles, [build["sets"]])
            elif wins * current[1] == current[0] * battles:
                current[2].append(build["sets"])
    ordered = sorted(best.items(), key=lambda item: (-item[1][0] / item[1][1], item[0]))
    return [{"character": name, "builds": sorted(sets)} for name, (_, _, sets) in ordered]


def rune_performance_summary(rankings):
    """Standard report with full-set averages and each wearer's best builds."""
    averages = rune_averages_by_character(rankings)
    best = []
    for name, rows in averages.items():
        first = rows[0]
        tied = [r["sets"] for r in rows
                if r["wins"] * first["battles"] == first["wins"] * r["battles"]]
        best.append({"character": name, "win_rate": first["win_rate"],
                     "wins": first["wins"], "battles": first["battles"],
                     "builds": tied})
    best.sort(key=lambda r: (-Fraction(r["wins"], r["battles"]), r["character"]))
    full = [{ "set": r["sets"][0], "wins": r["wins"], "battles": r["battles"],
              "win_rate": r["win_rate"]}
            for r in rankings if len(set(r["sets"])) == 1]
    return {"full_sets": full, "best_by_character": best}


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def versions():
    """Conservative engine fingerprint plus separately inspectable data versions."""
    import sys
    binary = ("twotone_reborn.dll" if sys.platform == "win32" else
              "libtwotone_reborn.dylib" if sys.platform == "darwin" else "libtwotone_reborn.so")
    source = {str(p.relative_to(ROOT)): file_hash(p) for p in sorted((ROOT / "reborn/src").glob("*.rs"))}
    source.update({p.name: file_hash(p) for p in
                   (Path(__file__), ROOT / "reborn/native_engine.py", ROOT / "runes.py",
                    ROOT / "benchmark_config.py")})
    return {
        "method": METHOD_VERSION,
        "characters": {n: digest([source["reborn/src/characters.rs"], source["reborn/src/extended.rs"], source["reborn/src/zero.rs"], source["reborn/src/autumn.rs"]]) for n in ROSTER},
        "runes": {n: source["reborn/src/runes.rs"] for n in SETS},
        "mechanics": digest(source),
        "binary": file_hash(ROOT / "reborn/target/release" / binary),
        "encounters": digest((PHASE1_LINEUPS, REFERENCE_FORMATIONS, TEAMMATE_FORMATIONS, PERFORMANCE_FORMATIONS)),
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


def schedule(count, start, reference=False, performance=False, teammates=False, runes=False):
    """Matched seeds, encounters and policies for every candidate in a stage."""
    if count < 1 or start < 0 or start + count > 2**64:
        raise ValueError("Invalid seed schedule")
    if (reference and performance or (teammates or runes) and not reference
            or teammates and runes):
        raise ValueError("Choose a single encounter schedule; discovery options require reference")
    if reference or performance:
        # Cover every scale/policy pairing in nine battles. Rotate evenly
        # across scales and policies as the sample grows.
        formations = tuple(TEAMMATE_FORMATIONS if teammates else
                           RUNE_DISCOVERY_FORMATIONS if runes else
                           PERFORMANCE_FORMATIONS if performance else REFERENCE_FORMATIONS)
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


@lru_cache(maxsize=64)
def batch_plan(matches):
    groups = defaultdict(list)
    for seed, encounter, profile in matches:
        groups[encounter, profile].append(seed)
    return BatchPlan(tuple(
        (GENERIC_FORMATIONS.get(encounter) or PHASE1_LINEUPS[encounter], profile, seeds)
        for (encounter, profile), seeds in groups.items()))


def prepare_allies(order):
    return PreparedAllies.from_configuration(order)


@lru_cache(maxsize=65536)
def unit_identity(name, sets, layout):
    return name, tuple(sorted(Counter(sets).items())), layout_totals(layout)


def simulate_job(job):
    config, matches = job[:2]
    rotate = len(job) == 3 and job[2]
    if not rotate:
        return prepare_allies(config).evaluate(batch_plan(tuple(matches)))
    orders = balanced_orders(config) if rotate else None
    groups = defaultdict(list)
    for seed, encounter, profile in matches:
        order = orders[seed % len(orders)] if orders else config
        groups[order, encounter, profile].append(seed)
    wins = 0
    inputs = {}
    for (order, encounter, profile), seeds in groups.items():
        if order not in inputs:
            inputs[order] = prepare_allies(order)
        enemies = GENERIC_FORMATIONS.get(encounter) or PHASE1_LINEUPS[encounter]
        battle = Prepared.from_allies(inputs[order], enemies, profile)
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
            while batch := list(islice(iterator, 256)):
                pending, inserts = {}, []
                keyed = []
                for label, config in batch:
                    # Layout ordering is immaterial once combat bonuses and set strengths match.
                    identity = tuple(unit_identity(n, s, l) for n, s, l in config)
                    score_key = digest((schedule_key, identity))
                    keyed.append((score_key, label, config))
                keys = tuple(dict.fromkeys(key for key, _, _ in keyed))
                placeholders = ",".join("?" for _ in keys)
                saved_scores = dict(db.execute(
                    f"SELECT key, wins FROM scores WHERE key IN ({placeholders})", keys))
                for score_key, label, config in keyed:
                    if score_key in saved_scores:
                        self.store.hits += 1
                        inserts.append((key, encode(label), saved_scores[score_key], len(matches)))
                    else:
                        pending.setdefault(score_key, []).append((label, config))
                jobs = [(items[0][1], matches, True) if rotate_allies else (items[0][1], matches)
                        for items in pending.values()]
                self.store.requested_battles += len(batch) * len(matches)
                self.store.executed_battles += len(jobs) * len(matches)
                self.store.reused_battles += (len(batch) - len(jobs)) * len(matches)
                chunksize = max(1, 256 // (self.workers * 4))
                results = (self.pool.map(simulate_job, jobs, chunksize=chunksize) if self.pool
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
                        rotate_allies=False, reference_team=None):
        candidates = list(candidates)
        initial = self.stage(kind + "_initial", name, dependencies, candidates,
                             schedule(DISCOVERY_BATTLES, 0, reference=True, teammates=kind == "teammates",
                                      runes=kind == "runes"), rotate_allies)
        rows = self.store.rows(initial["key"], len(candidates))
        manifest = {"kind": kind, "character": name, "versions": self.version,
                    "dependencies": {"initial": initial["key"]}, "top": limit}
        if reference_team is not None:
            manifest["reference_team"] = reference_team
        key = digest(manifest)
        saved = self.store.manifest(key)
        if saved:
            self.store.stage_hits += 1
            return saved
        if baseline:
            for row in rows:
                row["reference_wins"] = baseline["wins"]
                row["win_rate_delta"] = round(100 * (row["wins"] - baseline["wins"]) / row["battles"], 2)
        # Store.rows orders by wins then canonical label. All candidates in
        # this stage have the same number of battles, so this is already the
        # exact win-rate ordering used by win_rate_order.
        if kind == "stats":
            rows, tie_groups = shortlist_stat_ties(
                rows, limit, STAT_TIE_DIVERSITY_STATS.get(name, STATS), presorted=True)
            manifest["score_groups"] = tie_groups
            manifest["shortlist_policy"] = "Win rate first; spread representatives across tied stat allocations."
        manifest.update(key=key, candidate_count=len(rows), top=rows[:limit])
        if baseline:
            manifest["reference"] = baseline
        manifest = json.loads(encode(manifest))
        with self.store.db:
            self.store.db.executemany("INSERT INTO plans VALUES (?,?,?)",
                                      ((key, i, encode(row)) for i, row in enumerate(rows)))
            self.store.db.execute("INSERT INTO stages VALUES (?,?)", (key, encode(manifest)))
        return manifest

    def reference_discovery(self, kind, name, candidates, configure, limit):
        """Compare builds with three fixed generic allies, independent of named teams."""
        team = (name, "generic", "generic", "generic")
        dependencies = {"reference_team": team, "formation_order": "subject_first",
                        "ally_baseline": "shared reference unit"}
        return self.discovery_stage(
            kind, name, dependencies,
            ((label, configure(team, value)) for label, value in candidates), limit=limit,
            reference_team=team)

    def discover(self, kind, name):
        if name not in ROSTER:
            raise ValueError("Unknown character")
        if kind == "stats":
            return self.reference_discovery("stats", name, stat_allocations(),
                lambda team, layout: reference_configuration(team, name, layout=layout), STAT_TOP)
        if kind == "runes":
            return self.reference_discovery("runes", name, ((s, s) for s in builds()),
                lambda team, sets: reference_configuration(team, name, sets=sets), RUNE_TOP)
        if kind != "teammates":
            raise ValueError("Unknown discovery test")
        reference_config = reference_configuration((name, "generic", "generic", "generic"), name)
        reference_dependencies = {"unit": "shared baseline", "team": "subject plus three generic allies",
                                  "formations": TEAMMATE_FORMATIONS}
        initial = self.stage("teammates_reference_initial", name, reference_dependencies,
                             [("reference", reference_config)], schedule(DISCOVERY_BATTLES, 0, reference=True, teammates=True), True)
        baseline = {"wins": initial["top"][0]["wins"], "battles": DISCOVERY_BATTLES,
                    "keys": [initial["key"]]}
        def candidates():
            for others in combinations((n for n in ROSTER if n != name), 3):
                t = tuple(sorted((name, *others)))
                yield t, configuration(t)
        return self.discovery_stage(kind, name, {"equipment": "none", "reference": baseline["keys"],
                                               "formation_order": "balanced_slots_v1"},
                                    candidates(), limit=TEAM_TOP, baseline=baseline, rotate_allies=True)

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
                options = product(teams, sets, stats[:CHARACTER_STAT_TOP])
            elif kind == "rune":
                # Match every build across the same teams and stat allocations.
                options = product(teams, builds(), stats[:STAT_TOP])
            else:
                raise ValueError("Unknown performance test")
            for t, s, stat in options:
                allies = {n: self.equipped(lists, n) for n in t if n != name}
                layout = freeze_layout(stat["layout"])
                label = {"team": t, "sets": s, "layout": layout}
                yield label, configuration(t, name, s, layout, allies)
        return self.stage(kind, name, deps, candidates(), schedule(self.validation_battles, 10000, performance=True))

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
                    manifest = self.performance(kind, name, lists)
                    if kind == "character":
                        rows = self.store.rows(manifest["key"], manifest["candidate_count"])
                        summary = average_selected_teams(rows)
                        manifest = {k: v for k, v in manifest.items() if k != "top"}
                        manifest["team_average"] = summary
                    report[kind][name] = manifest
        if report["character"]:
            rows = [{"character": n, **manifest["team_average"]}
                    for n, manifest in report["character"].items()]
            report["character_rankings"] = sorted(
                rows, key=team_average_order)
        if report["rune"]:
            rankings = rank_rune_builds({
                name: self.store.rows(manifest["key"], manifest["candidate_count"])
                for name, manifest in report["rune"].items()})
            report["rune_performance_summary"] = rune_performance_summary(rankings)
            report["rune_rankings"] = rankings
            report["rune_rankings_by_character"] = rune_averages_by_character(rankings)
            # A rune performance report always exposes every pooled build average.
            for name, manifest in report["rune"].items():
                manifest.pop("top", None)
                manifest["build_averages"] = report["rune_rankings_by_character"][name]
            summary = [{k: r[k] for k in ("sets", "wins", "battles", "win_rate")} for r in rankings]
            report["full_rune_rankings"] = [r for r in summary if len(set(r["sets"])) == 1]
            report["mixed_rune_rankings"] = [r for r in summary if len(set(r["sets"])) == 2]
            report["best_runes_by_character"] = best_runes_by_character(rankings)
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
    parser.add_argument("--detailed-runes", action="store_true",
                        help="Include all mixed-build and discovery details in rune reports")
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
            if args.test == "rune" and not args.detailed_runes:
                result = {**result["rune_performance_summary"], "reuse": result["reuse"]}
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
