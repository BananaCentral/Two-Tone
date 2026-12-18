"""Seeded battle and benchmark-policy runner for Two-Tone Phase 1."""

from __future__ import annotations

from fractions import Fraction
from dataclasses import replace
from math import sqrt
import random
from typing import Any, Iterable

from enemy_controller import Phase1Battle, phase1_enemies, run_enemy_turn
from hpi_attribution import attribute_hpi
from two_tone import UnitSpec, round_ratio, round_value


TEST_PROFILES = {
    "basic_focused": {"basic": 75, "skill": 25, "ultimate": 25},
    "skill_focused": {"basic": 25, "skill": 75, "ultimate": 75},
    "balanced": {"basic": 50, "skill": 50, "ultimate": 50},
}
# 25 paired trials give a worst-case Wilson 95% margin of about 18.3 percentage
# points per profile and encounter.
DEFAULT_SEEDS = tuple(range(25))

SINGLE_TARGET_WEIGHTS = {"lowest_hp": 50, "highest_hp": 30, "random": 20}
SOUL_ENHANCE_WEIGHTS = {1: 40, 3: 30, 5: 20, 7: 10}

# Arithmetic mean of each category's Single, Blast, and AoE multiplier.
QUOTA_MULTIPLIER_QUARTERS = {
    "passive": 2,
    "basic": 3,
    "skill": 5,
    "ultimate": 7,
}


def quota_face_value(attack: int, ability_category: str) -> int:
    """Return one action's shape-averaged face-value quota contribution."""
    try:
        quarters = QUOTA_MULTIPLIER_QUARTERS[ability_category]
    except KeyError as exc:
        raise ValueError(f"Unknown ability category: {ability_category}") from exc
    return round_ratio(attack * quarters, 4)


SKILL_ACTIONS = {
    "soul": "enhance",
    "dawn": "sponsor",
    "dylan": "first_strike",
    "luna": "exposed",
    "logan": "blood_shield",
    "tsunade": "body_slam",
    "lily": "arcane_acid",
}
ULTIMATE_ACTIONS = {
    "soul": "lethal_slash",
    "dawn": "investment_ultimate",
    "dylan": "ambush",
    "luna": "meteor_shower",
    "logan": "blood_thirst",
    "tsunade": "thrash",
    "lily": "primordial_energy",
}


def _fraction_text(value: Any) -> str:
    return f"{value.numerator}/{value.denominator}"


def _log_choice(battle: Phase1Battle, actor_id: str, target_id: str,
                selection: str, **details: Any) -> None:
    battle._emit("target.selected", "system.ally_target", actor_id, target_id,
                 ["domain.targeting", "target.enemy"],
                 amount={"selection": selection, **details})


def choose_single_enemy_target(battle: Phase1Battle, actor_id: str) -> str:
    """Apply the rating policy: 50 lowest HP, 30 highest HP, 20 random."""
    living = battle._living_ids("enemy")
    if not living:
        raise ValueError("There is no living enemy to target")
    rng = battle.target_rng
    draw = rng.randint(1, 100)
    if draw <= 50:
        strategy = "lowest_hp"
        minimum = min(battle.units[uid].current_hp for uid in living)
        tied = [uid for uid in living if battle.units[uid].current_hp == minimum]
    elif draw <= 80:
        strategy = "highest_hp"
        maximum = max(battle.units[uid].current_hp for uid in living)
        tied = [uid for uid in living if battle.units[uid].current_hp == maximum]
    else:
        strategy = "random"
        tied = living
    chosen = rng.choice(tied)
    _log_choice(battle, actor_id, chosen, strategy,
                weights=SINGLE_TARGET_WEIGHTS, draw=draw,
                draw_range=[1, sum(SINGLE_TARGET_WEIGHTS.values())],
                tied_candidates=tied, hp={uid: battle.units[uid].current_hp for uid in tied})
    return chosen


def choose_blast_center(battle: Phase1Battle, actor_id: str) -> str:
    living = battle._living_ids("enemy")
    if not living:
        raise ValueError("There is no living enemy to target")
    order = battle.formation["enemy"]
    scores: dict[str, int] = {}
    for center in living:
        index = order.index(center)
        covered = order[max(0, index - 1):index + 2]
        scores[center] = sum(uid in living for uid in covered)
    maximum = max(scores.values())
    tied = [uid for uid in living if scores[uid] == maximum]
    chosen = battle.target_rng.choice(tied)
    _log_choice(battle, actor_id, chosen, "blast_max_targets",
                target_counts=scores, tied_candidates=tied)
    return chosen


def _weighted_action(battle: Phase1Battle, actor_id: str,
                     profile: dict[str, int]) -> str:
    can_skill = battle.skill_points > 0 and actor_id in battle.units
    character = battle.units[actor_id].spec.character
    can_skill = can_skill and character in SKILL_ACTIONS
    if character == "logan":
        can_skill = can_skill and battle._can_blood_shield(battle.units[actor_id])
    eligible = [("basic", profile["basic"])]
    if can_skill:
        eligible.append(("skill", profile["skill"]))
    total = sum(weight for _, weight in eligible)
    draw = battle.action_rng.randint(1, total)
    boundary = 0
    selected = eligible[-1][0]
    for action, weight in eligible:
        boundary += weight
        if draw <= boundary:
            selected = action
            break
    battle._emit("action.policy_selected", "system.rating_policy", actor_id, None,
                 ["domain.turn_order", "domain.random"],
                 amount={"weights": dict(eligible), "draw": draw,
                         "draw_range": [1, total], "selected": selected})
    return selected



def _weighted_soul_enhances(battle: Phase1Battle, actor_id: str) -> int:
    """Roll only affordable counts, retaining each option's original weight."""
    eligible = {count: weight for count, weight in SOUL_ENHANCE_WEIGHTS.items()
                if count <= battle.skill_points}
    if not eligible:
        raise ValueError("Soul needs at least one Skill Point to select Skill")
    total = sum(eligible.values())
    draw = battle.action_rng.randint(1, total)
    boundary = 0
    selected = next(iter(eligible))
    for count, weight in eligible.items():
        boundary += weight
        if draw <= boundary:
            selected = count
            break
    battle._emit("action.policy_selected", "system.soul_enhance_count", actor_id, None,
                 ["domain.turn_order", "domain.random"],
                 amount={"weights": {str(k): v for k, v in eligible.items()},
                         "draw": draw, "draw_range": [1, total], "selected": selected,
                         "available_sp": battle.skill_points})
    return selected


def _use_ultimate(battle: Phase1Battle, actor_id: str,
                  profile: dict[str, int], dawn_target_policy="highest_attack") -> None:
    actor = battle.units[actor_id]
    action = ULTIMATE_ACTIONS.get(actor.spec.character)
    if (not actor.alive or actor.stunned_turns or action is None
            or actor.energy < actor.spec.ultimate_cost):
        return
    if action == "investment_ultimate" and not any(
            uid != actor_id for uid in battle._living_ids(actor.spec.side)):
        return
    roll = battle.action_rng.randint(1, 100)
    use = roll <= profile["ultimate"]
    battle._emit("ultimate.check", "system.rating_policy", actor_id, None,
                 ["domain.resource", "domain.random"],
                 amount={"chance_percent": profile["ultimate"], "roll": roll,
                         "range": [1, 100], "used": use})
    if not use:
        return
    target_id = None
    if action == "investment_ultimate":
        if dawn_target_policy == "lowest_energy":
            candidates = [uid for uid in battle._living_ids("ally") if uid != actor_id]
            target_id = min(candidates, key=lambda uid: (
                battle.units[uid].energy, -battle.units[uid].spec.stats.attack))
        else:
            target_id = _highest_attack_ally(battle, actor_id, exclude_self=True)
    elif action == "ambush":
        target_id = None
    battle.act(actor_id, action, target_id=target_id)


def check_all_ultimates(battle: Phase1Battle, profile: dict[str, int],
                        dawn_target_policy="highest_attack") -> None:
    """Check each eligible character once at a turn boundary in formation order."""
    for uid in battle.formation["ally"]:
        if battle.outcome is not None:
            break
        _use_ultimate(battle, uid, profile, dawn_target_policy)


def ready_after_ultimate_checks(battle: Phase1Battle) -> list[str]:
    """Refresh readiness after an Ultimate may have killed or delayed a unit."""
    if battle.outcome is not None:
        return []
    return [uid for uid, unit in battle.units.items()
            if unit.alive and unit.action_progress >= 1]


def _highest_attack_ally(battle: Phase1Battle, actor_id: str, exclude_self=False) -> str:
    living = battle._living_ids("ally")
    if exclude_self:
        living = [uid for uid in living if uid != actor_id]
    highest = max(battle.units[uid].spec.stats.attack for uid in living)
    tied = [uid for uid in living if battle.units[uid].spec.stats.attack == highest]
    target = battle.target_rng.choice(tied)
    battle._emit("target.selected", "system.ally_support_target", actor_id, target,
                 ["domain.targeting", "target.ally"],
                 amount={"selection": "highest_attack", "tied_candidates": tied})
    return target


def _perform_ally_turn(battle: Phase1Battle, actor_id: str,
                       profile: dict[str, int]) -> None:
    if not battle.start_turn(actor_id):
        return
    if battle.outcome is not None:
        # Start-of-turn reactions can end the battle.
        battle.end_turn()
        return
    actor = battle.units[actor_id]
    choice = _weighted_action(battle, actor_id, profile)
    character = actor.spec.character

    # Roll once among affordable counts using their original weights.
    # Recycle may restore SP during the chosen sequence.
    if choice == "skill" and character == "soul":
        count = _weighted_soul_enhances(battle, actor_id)
        for _ in range(count):
            battle.act(actor_id, "enhance")

    if choice == "skill" and character == "dawn" and any(
            uid != actor_id for uid in battle._living_ids("ally")):
        target_id = _highest_attack_ally(battle, actor_id, exclude_self=True)
        battle.act(actor_id, "sponsor", target_id=target_id)
        return
    if choice == "skill" and character == "dylan":
        battle.act(actor_id, "first_strike",
                   target_id=choose_single_enemy_target(battle, actor_id))
        return
    if choice == "skill" and character == "luna":
        battle.act(actor_id, "exposed")
        return
    if choice == "skill" and character == "lily":
        battle.act(actor_id, "arcane_acid")
        return
    if choice == "skill" and character == "tsunade":
        battle.act(actor_id, "body_slam", target_id=choose_blast_center(battle, actor_id))
        return
    if choice == "skill" and character == "logan":
        battle.act(actor_id, "blood_shield")
        return

    if character in {"dylan", "logan"}:
        target_id = choose_blast_center(battle, actor_id)
    elif character in {"soul", "dawn", "tsunade"}:
        target_id = choose_single_enemy_target(battle, actor_id)
    else:
        target_id = None
    battle.act(actor_id, "basic", target_id=target_id)


def run_weighted_battle(allies: Iterable[UnitSpec], grunt_kinds: Iterable[str],
                        profile_name: str, *, seed: int,
                        max_turns: int = 10000, include_events: bool = False,
                        include_state: bool = False,
                        dawn_target_policy: str = "highest_attack",
                        _trace_only: bool = False,
                        outcome_only: bool = False,
                        fast_attribution: bool = False) -> dict[str, Any]:
    """Run one Phase 1 battle under one approved weighted action profile.

    Returns direct HP loss and fixed-path HPI attribution alongside the
    optional event trace.
    """
    if profile_name not in TEST_PROFILES:
        raise ValueError(f"Unknown test profile: {profile_name}")
    if dawn_target_policy not in ("highest_attack", "other_ally", "lowest_energy"):
        raise ValueError("Unknown Dawn Ultimate targeting policy")
    allies, grunt_kinds = tuple(allies), tuple(grunt_kinds)
    profile = TEST_PROFILES[profile_name]
    compact = (True if outcome_only and not (_trace_only or include_events)
               else "attribution" if fast_attribution and not include_events else False)
    battle = Phase1Battle(allies, phase1_enemies(grunt_kinds), seed=seed, compact_events=compact)
    # Independent streams keep action-policy draws from shifting enemy and
    # target draws. The same seed set can be paired across the three profiles.
    battle.action_rng = random.Random(seed + 1_000_003)
    battle.target_rng = random.Random(seed + 2_000_033)
    battle.tie_rng = random.Random(seed + 3_000_091)
    completed_turns = 0

    while battle.outcome is None and completed_turns < max_turns:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        check_all_ultimates(battle, profile, dawn_target_policy)
        if battle.outcome is not None:
            break
        ready = ready_after_ultimate_checks(battle)
        if not ready:
            # A delay or defeat removed every ready unit. Advance the timeline.
            continue
        if len(ready) == 1:
            actor_id = ready[0]
        else:
            actor_id = battle.tie_rng.choice(ready)
            battle._emit("turn.actor_selected", "system.turn_tiebreak",
                         actor_id, actor_id,
                         ["domain.turn_order", "domain.random"],
                         amount={"ready_units": ready, "selection": "seeded_random"})
        if battle.units[actor_id].spec.side == "enemy":
            run_enemy_turn(battle, actor_id)
        else:
            _perform_ally_turn(battle, actor_id, profile)
        completed_turns += 1

    enemy_ids = set(battle.formation["enemy"])
    if _trace_only:
        events = battle.events
        if fast_attribution:
            # Shadow attribution only reads enemy actions, damage and revives.
            events = [e for e in events if e["event_type"] in
                      ("action.resolved", "health.damage", "health.revive_restore")]
        return {"events": events}
    if outcome_only:
        return {"outcome": battle.outcome or "turn_limit", "completed_turns": completed_turns}
    from delay_attribution import delay_gates, delay_sources, stun_gates, stun_sources
    gates = {}
    for source in sorted(delay_sources(battle.events, enemy_ids)):
        shadow_team = [replace(unit, disabled_mechanics=(
            *unit.disabled_mechanics, "rune.dark_matter"))
            if unit.unit_id == source else unit for unit in allies]
        shadow = run_weighted_battle(
            shadow_team, grunt_kinds, profile_name, seed=seed, max_turns=max_turns,
            dawn_target_policy=dawn_target_policy, _trace_only=True, fast_attribution=fast_attribution)
        for event_id, sources in delay_gates(
                battle.events, shadow["events"], source, battle.formation["ally"], enemy_ids).items():
            gates.setdefault(event_id, set()).update(sources)
    for source in sorted(stun_sources(battle.events, battle.formation["ally"], enemy_ids)):
        shadow_team = [replace(unit, disabled_mechanics=(*unit.disabled_mechanics, "status.stun"))
                       if unit.unit_id == source else unit for unit in allies]
        shadow = run_weighted_battle(
            shadow_team, grunt_kinds, profile_name, seed=seed, max_turns=max_turns,
            dawn_target_policy=dawn_target_policy, _trace_only=True, fast_attribution=fast_attribution)
        for event_id, sources in stun_gates(
                battle.events, shadow["events"], source, battle.formation["ally"], enemy_ids).items():
            gates.setdefault(event_id, set()).update(sources)
    attribution = attribute_hpi(battle.events, battle.formation["ally"], enemy_ids,
                                include_records=include_events, delay_action_gates=gates,
                                verify_replays=not fast_attribution or include_events)
    hp_loss_by_actor: dict[str, int] = {}
    enemy_hp_removed = 0
    for event in battle.events:
        if event["event_type"] != "health.damage":
            continue
        applied = int(event["amount"].get("applied", 0))
        if event["target_id"] in enemy_ids:
            enemy_hp_removed += applied
            if event["actor_id"] is not None:
                hp_loss_by_actor[event["actor_id"]] = (
                    hp_loss_by_actor.get(event["actor_id"], 0) + applied)
    return {
        "profile": profile_name,
        "seed": seed,
        "outcome": battle.outcome or "turn_limit",
        "completed_turns": completed_turns,
        "enemy_hp_removed": enemy_hp_removed,
        "direct_hp_loss_by_actor": hp_loss_by_actor,
        "hpi_attribution": {key: value for key, value in attribution.items()
                            if key != "records" or include_events},
        "state": battle.state() if include_state else None,
        "events": battle.events if include_events else None,
        "delay_action_gates": {key: sorted(value) for key, value in gates.items()}
                              if include_events else None,
    }


def _wilson_interval(wins: int, trials: int) -> tuple[float, float] | None:
    if trials == 0:
        return None
    z = 1.959963984540054
    proportion = wins / trials
    denominator = 1 + z * z / trials
    center = (proportion + z * z / (2 * trials)) / denominator
    margin = z * sqrt(
        proportion * (1 - proportion) / trials
        + z * z / (4 * trials * trials)
    ) / denominator
    return (max(0.0, center - margin) * 100,
            min(1.0, center + margin) * 100)


def run_grunt_suite(allies: Iterable[UnitSpec], grunt_kinds: Iterable[str],
                    seeds: Iterable[int] = DEFAULT_SEEDS, *,
                    include_trials: bool = False,
                    include_events: bool = False, executor=None) -> dict[str, Any]:
    """Run profiles on paired seeds and return compact aggregates.

    The seed set and team are held constant across profiles. By default, the
    suite discards per-battle state and event traces after accumulating metrics.
    """
    roster = list(allies)
    kinds = list(grunt_kinds)
    seed_list = list(seeds)
    if not seed_list:
        raise ValueError("Provide at least one seed for repeated trials")
    if len(set(seed_list)) != len(seed_list):
        raise ValueError("Trial seeds must be unique")

    profiles: dict[str, Any] = {}
    for profile_name in TEST_PROFILES:
        trials = (executor.weighted(roster, kinds, profile_name, seed_list,
                                    include_events=include_events) if executor else [
            run_weighted_battle(
                roster, kinds, profile_name, seed=seed,
                include_events=include_events, include_state=False)
            for seed in seed_list
        ])
        completed = [row for row in trials
                     if row["outcome"] in {"ally_victory", "enemy_victory"}]
        wins = sum(row["outcome"] == "ally_victory" for row in completed)
        count = len(completed)
        hpi_values = [row["enemy_hp_removed"] for row in completed]
        actor_ids = [unit.unit_id for unit in roster]
        means = {
            actor_id: (sum(row["direct_hp_loss_by_actor"].get(actor_id, 0)
                           for row in completed) / count if count else 0.0)
            for actor_id in actor_ids
        }
        win_rate = 100 * wins / count if count else 0.0
        hpi_mean = sum(hpi_values) / count if count else 0.0
        hpi_se = (sqrt(sum((value - hpi_mean) ** 2 for value in hpi_values)
                       / (count - 1) / count)
                  if count > 1 else None)
        hpi_ci = ([max(0.0, hpi_mean - 1.96 * hpi_se),
                   hpi_mean + 1.96 * hpi_se]
                  if hpi_se is not None else None)
        actor_hpi_stats = {}
        for actor_id in actor_ids:
            values = [row["direct_hp_loss_by_actor"].get(actor_id, 0)
                      for row in completed]
            mean = sum(values) / count if count else 0.0
            se = (sqrt(sum((value - mean) ** 2 for value in values)
                       / (count - 1) / count)
                  if count > 1 else None)
            actor_hpi_stats[actor_id] = {
                "mean": round(mean, 2),
                "standard_error": round(se, 2) if se is not None else None,
                "approx_95_percent_interval": (
                    [round(max(0.0, mean - 1.96 * se), 2),
                     round(mean + 1.96 * se, 2)]
                    if se is not None else None),
            }
        attributed_means = {
            actor_id: (sum(row["hpi_attribution"]["hpi_by_actor"].get(actor_id, 0)
                           for row in completed) / count if count else 0.0)
            for actor_id in actor_ids}
        defensive_means = {
            actor_id: {
                metric: round(sum(row["hpi_attribution"]["defensive_by_actor"]
                                 .get(actor_id, {}).get(metric, 0)
                                 for row in completed) / count, 2) if count else 0.0
                for metric in ("hp_restored", "shield_absorbed", "shield_granted",
                               "hp_spent", "taunt_redirects",
                               "redirected_hp_lost_by_taunter")}
            for actor_id in actor_ids}
        profiles[profile_name] = {
            "completed_battles": count,
            "incomplete_battles": len(trials) - count,
            "wins": wins,
            "losses": count - wins,
            "win_rate_percent": round(win_rate, 2),
            "win_rate_95_percent_wilson_interval": (
                [round(value, 2) for value in interval]
                if (interval := _wilson_interval(wins, count)) is not None
                else None),
            "mean_enemy_hp_removed": round(hpi_mean, 2),
            "enemy_hp_removed_standard_error": (
                round(hpi_se, 2) if hpi_se is not None else None),
            "enemy_hp_removed_approx_95_percent_interval": (
                [round(value, 2) for value in hpi_ci] if hpi_ci else None),
            "mean_direct_hp_loss_by_actor": {
                actor_id: round(value, 2) for actor_id, value in means.items()},
            "mean_attributed_hpi_by_actor": {
                actor_id: round(value, 2) for actor_id, value in attributed_means.items()},
            "mean_defensive_metrics_by_actor": defensive_means,
            "pending_hpi_mechanisms": sorted({
                mechanism for row in completed
                for mechanism in row["hpi_attribution"]["pending_mechanisms"]}),
            "direct_hp_loss_uncertainty_by_actor": actor_hpi_stats,
            "mean_turns": round(
                sum(row["completed_turns"] for row in completed) / count, 2)
                if count else 0.0,
        }
        if include_trials:
            profiles[profile_name]["trials"] = trials

    return {
        "seed_set": seed_list,
        "paired_profiles": True,
        "profiles": profiles,
        "rating_status": "fixed-path HPI attribution applied; quota scoring not applied",
    }
