"""Joint team, rune and stat search for Reborn performance reports."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import random
from time import perf_counter

import hierarchical_performance as h

JOINT_VERSION = 1
INITIAL_CANDIDATES = 216
SHORTLIST = 40
EXPLORE_SLOTS = 10
INITIAL_BATTLES = 20
REFINEMENT_BATTLES = 60
TEAM_COUNT = 5
FINAL_START = 1_000_000


@lru_cache(maxsize=1)
def stat_pool():
    """Legal layouts, one representative per distinct allocation."""
    return tuple(layout for _, layout in h.stat_allocations())


@lru_cache(maxsize=1)
def rune_pool():
    return tuple(h.builds())


def matches(count, start):
    """Balanced scenario/profile blocks, shared by every candidate."""
    if count < 1 or start < 0 or start + count > 2**64:
        raise ValueError("Invalid seed range")
    generic = tuple(h.REFERENCE_FORMATIONS)
    named = tuple(sorted(h.PHASE1_LINEUPS))
    # Half the weight goes to generic strengths and half to named encounters.
    contexts = [(e, p) for e in generic for p in h.PROFILES for _ in named]
    contexts += [(e, p) for e in named for p in h.PROFILES for _ in generic]
    rng = random.Random(72631)
    rng.shuffle(contexts)
    return tuple((seed, *contexts[seed % len(contexts)])
                 for seed in range(start, start + count))


def candidate(team, sets, layout):
    return {"team": tuple(sorted(team)), "sets": tuple(sets),
            "layout": h.freeze_layout(layout)}


def identity(c):
    return h.encode(candidate(c["team"], c["sets"], c["layout"]))


def initial_candidates(name, seed=0):
    rng = random.Random(f"joint-v{JOINT_VERSION}:{name}:{seed}")
    teams = [tuple(sorted((name, *others)))
             for others in combinations((n for n in h.ROSTER if n != name), 3)]
    runes = list(rune_pool())
    layouts = list(stat_pool())
    rng.shuffle(teams)
    rng.shuffle(runes)
    rng.shuffle(layouts)
    # Visit every team and rune before repeating either list.
    result, seen = [], set()
    for i in range(max(INITIAL_CANDIDATES, len(teams), len(runes))):
        c = candidate(teams[i % len(teams)], runes[i % len(runes)], layouts[i % len(layouts)])
        if identity(c) not in seen:
            seen.add(identity(c))
            result.append(c)
    return result


def diverse_shortlist(rows, seed):
    """Reserve exploration slots so noisy early scores cannot remove all diversity."""
    ordered = sorted(rows, key=h.win_rate_order)
    selected = ordered[:SHORTLIST - EXPLORE_SLOTS]
    rest = ordered[SHORTLIST - EXPLORE_SLOTS:]
    rng = random.Random(seed)
    rng.shuffle(rest)
    teams = {tuple(r["candidate"]["team"]) for r in selected}
    runes = {tuple(r["candidate"]["sets"]) for r in selected}
    while rest and len(selected) < SHORTLIST:
        i = max(range(len(rest)), key=lambda j: (
            tuple(rest[j]["candidate"]["team"]) not in teams,
            tuple(rest[j]["candidate"]["sets"]) not in runes))
        row = rest.pop(i)
        selected.append(row)
        teams.add(tuple(row["candidate"]["team"]))
        runes.add(tuple(row["candidate"]["sets"]))
    return selected


def mutations(name, rows, seed):
    rng = random.Random(seed)
    teams = [tuple(sorted((name, *others)))
             for others in combinations((n for n in h.ROSTER if n != name), 3)]
    layouts, runes = stat_pool(), rune_pool()
    out, seen = [], set()

    def add(c):
        key = identity(c)
        if key not in seen:
            out.append(c)
            seen.add(key)

    for row in rows:
        add(row["candidate"])
    for i, row in enumerate(rows):
        base = row["candidate"]
        parts = [base["team"], base["sets"], base["layout"]]
        # Try a one-component change and a two-component change.
        for size in (1, 2):
            for _ in range(30):
                changed = rng.sample(range(3), size)
                values = parts.copy()
                for j in changed:
                    values[j] = rng.choice((teams, runes, layouts)[j])
                old = len(out)
                add(candidate(*values))
                if len(out) > old:
                    break
    return out


def select_teams(rows, count=TEAM_COUNT):
    """Choose one build per distinct team using discovery scores only."""
    selected, seen = [], set()
    for row in sorted(rows, key=h.win_rate_order):
        team = tuple(row["candidate"]["team"])
        if team not in seen:
            selected.append(row)
            seen.add(team)
        if len(selected) == count:
            break
    return selected


def evaluate(engine, kind, name, candidates, schedule, dependencies):
    def jobs():
        for c in candidates:
            c = candidate(c["team"], c["sets"], c["layout"])
            yield c, h.configuration(c["team"], name, c["sets"], c["layout"])
    return engine.stage("joint_" + kind, name,
                        {"joint_version": JOINT_VERSION, **dependencies},
                        jobs(), schedule, rotate_allies=True)


def search(engine, name, seed=0):
    start = seed * 1000
    initial = initial_candidates(name, seed)
    first = evaluate(engine, "initial", name, initial, matches(INITIAL_BATTLES, start),
                     {"seed": seed})
    rows = engine.store.rows(first["key"], first["candidate_count"])
    short = diverse_shortlist(rows, f"short:{name}:{seed}")
    refined = mutations(name, short, f"mutate:{name}:{seed}")
    # Reuse the first 20 matches for surviving configurations. New mutations
    # receive the same prefix, then every refinement candidate gets 40 more.
    prefix = evaluate(engine, "refine_prefix", name, refined, matches(INITIAL_BATTLES, start),
                      {"initial": first["key"], "seed": seed})
    second = evaluate(engine, "refine", name, refined,
                      matches(REFINEMENT_BATTLES - INITIAL_BATTLES, start + INITIAL_BATTLES),
                      {"prefix": prefix["key"], "seed": seed})
    early = {identity(r["candidate"]): r for r in
             engine.store.rows(prefix["key"], prefix["candidate_count"])}
    rows = []
    for row in engine.store.rows(second["key"], second["candidate_count"]):
        prior = early[identity(row["candidate"])]
        wins = prior["wins"] + row["wins"]
        battles = prior["battles"] + row["battles"]
        rows.append({"candidate": row["candidate"], "wins": wins, "battles": battles,
                     "win_rate": round(100 * wins / battles, 2)})
    selected = select_teams(rows)
    return {"initial_key": first["key"], "prefix_key": prefix["key"],
            "refine_key": second["key"], "initial_candidates": len(initial),
            "refined_candidates": len(refined), "selected": selected}


def run(engine, names, mode="complete", search_seed=0, validation_start=FINAL_START):
    if not 0 <= search_seed < 1000:
        raise ValueError("Search seed must be between 0 and 999")
    discovery_start = search_seed * 1000
    if validation_start < 0 or validation_start + engine.validation_battles > 2**64:
        raise ValueError("Invalid validation seed range")
    if validation_start < discovery_start + REFINEMENT_BATTLES and validation_start + engine.validation_battles > discovery_start:
        raise ValueError("Discovery and validation seed ranges must not overlap")
    start = perf_counter()
    before = (engine.store.stage_hits, engine.store.hits, engine.store.misses,
              engine.store.requested_battles, engine.store.executed_battles,
              engine.store.reused_battles)
    names = tuple(names)
    searches = {name: search(engine, name, search_seed) for name in names}
    report = {"version": engine.version, "joint_version": JOINT_VERSION,
              "method": "joint search, independent validation",
              "search_seed": search_seed, "validation_start": validation_start,
              "discovery": searches, "character": {}, "rune": {}}
    for name, result in searches.items():
        chosen = [r["candidate"] for r in result["selected"]]
        if mode in ("complete", "character"):
            stage = evaluate(engine, "character", name, chosen,
                             matches(engine.validation_battles, validation_start),
                             {"refine": result["refine_key"]})
            rows = engine.store.rows(stage["key"], stage["candidate_count"])
            report["character"][name] = {"key": stage["key"],
                                         "team_average": h.average_selected_teams(rows)}
        if mode in ("complete", "rune"):
            # Every full/mixed build gets the same selected teams and layouts.
            options = [candidate(c["team"], sets, c["layout"])
                       for c in chosen for sets in rune_pool()]
            stage = evaluate(engine, "rune", name, options,
                             matches(engine.validation_battles, FINAL_START),
                             {"refine": result["refine_key"]})
            report["rune"][name] = stage
    if report["character"]:
        rows = [{"character": n, **m["team_average"]} for n, m in report["character"].items()]
        report["character_rankings"] = sorted(rows, key=h.team_average_order)
    if report["rune"]:
        rankings = h.rank_rune_builds({
            n: engine.store.rows(m["key"], m["candidate_count"])
            for n, m in report["rune"].items()})
        report["rune_rankings"] = rankings
        report["full_rune_rankings"] = [r for r in rankings if len(set(r["sets"])) == 1]
        report["mixed_rune_rankings"] = [r for r in rankings if len(set(r["sets"])) == 2]
        report["best_runes_by_character"] = h.best_runes_by_character(rankings)
    after = (engine.store.stage_hits, engine.store.hits, engine.store.misses,
             engine.store.requested_battles, engine.store.executed_battles,
             engine.store.reused_battles)
    counts = [a - b for a, b in zip(after, before)]
    report["reuse"] = dict(zip(("stage_hits", "battle_hits", "battle_batches_executed",
                               "requested_battles", "executed_battles", "reused_battles"), counts))
    report["reuse"]["failed_battles"] = 0
    report["elapsed_seconds"] = round(perf_counter() - start, 3)
    return report
