"""Calculate Phase 1 team-context character ratings from seeded battles."""

from __future__ import annotations

from fractions import Fraction

from combat_data import UnitSpec, aurora_spec, angel_spec, dawn_spec, dylan_spec, logan_spec, lily_spec, luna_spec, soul_spec, tsunade_spec, shade_spec, zero_spec

PHASE1_LINEUPS = {
    "monkeys": ("monkey",) * 5,
    "goblins": ("goblin",) * 5,
    "slimes": ("slime",) * 5,
    "tiger_unicorn_monkey_goblin": ("tiger", "unicorn", "monkey", "goblin"),
    "tiger_unicorn_goblin_slime": ("tiger", "unicorn", "goblin", "slime"),
    "tiger_unicorn_slime_monkey": ("tiger", "unicorn", "slime", "monkey"),
    "bear_tiger_monkey_goblin": ("bear", "tiger", "monkey", "goblin"),
    "bear_unicorn_goblin_slime": ("bear", "unicorn", "goblin", "slime"),
    "bear_tiger_slime_monkey": ("bear", "tiger", "slime", "monkey"),
}
PHASE1_ROSTER = (soul_spec, dawn_spec, dylan_spec, luna_spec)
CHARACTER_FACTORIES = {factory().character: factory for factory in (*PHASE1_ROSTER, logan_spec, tsunade_spec, lily_spec, angel_spec, aurora_spec, shade_spec, zero_spec)}


def rank_ratings(ratings, field="win_rate"):
    """Order published ratings by descending win rate, then by name."""
    return dict(sorted(ratings.items(), key=lambda item: (
        item[1].get(field) is None,
        -(item[1].get(field) or 0),
        item[0],
    )))


def ranked_character_ratings(ratings):
    """Keep character details while adding the overall win-rate rank."""
    return {name: {**row, "rank": rank}
            for rank, (name, row) in enumerate(rank_ratings(ratings).items(), 1)}


def character_rating_table(ratings):
    """Match the compact Rune ratings view using overall win rate."""
    return {name: {key: row[key] for key in ("rank", "win_rate", "wins", "battles", "formation_count",
                                            "best_rune_set", "best_rune_win_rate")
                   if key in row}
            for name, row in ranked_character_ratings(ratings).items()}


def with_best_full_runes(ratings, rune_ratings):
    """Attach each wearer's highest observed full-set win rate."""
    result = {}
    for name, row in ratings.items():
        candidates = [r for r in rune_ratings.values()
                      if r["wearer"] == name and len(r["sets"]) == 4
                      and len(set(r["sets"])) == 1 and r.get("battles", 0) > 0]
        best = min(candidates, key=lambda r: (
            -Fraction(r["wins"], r["battles"]), r["sets"][0])) if candidates else None
        result[name] = {**row, "best_rune_set": best["sets"][0] if best else None,
                        "best_rune_win_rate": best["win_rate"] if best else None}
    return result



def aggregate_team_ratings(teams):
    """Weight each tested team equally for each participating character."""
    teams = list(teams)
    if not teams:
        raise ValueError("Provide at least one team report")
    if len({tuple(t["team_ids"]) for t in teams}) != len(teams):
        raise ValueError("Duplicate team compositions")
    if any(t["benchmark"] != teams[0]["benchmark"] for t in teams[1:]):
        raise ValueError("Team reports must use the same benchmark configuration")
    contexts = {}
    for team in teams:
        for name, row in team["ratings"].items():
            contexts.setdefault(name, []).append(row["win_rate"])
    return rank_ratings({name: {"win_rate": round(sum(values) / len(values), 2),
                                "overall_rating": round(sum(values) / len(values), 2),
                                "team_contexts": len(values)} for name, values in contexts.items()})
