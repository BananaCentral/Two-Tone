"""Seeded battle and benchmark-policy runner for Two-Tone Phase 1."""

from __future__ import annotations

from typing import Any, Iterable

from enemy_controller import Phase1Battle, phase1_grunts
from two_tone import UnitSpec


TEST_PROFILES = {
    "basic_focused": {"basic": 75, "skill": 25, "ultimate": 25},
    "skill_focused": {"basic": 25, "skill": 75, "ultimate": 75},
    "balanced": {"basic": 50, "skill": 50, "ultimate": 50},
}

SINGLE_TARGET_WEIGHTS = {"random": 25, "lowest_hp": 50, "highest_hp": 50}

SKILL_ACTIONS = {
    "soul": "enhance",
    "dawn": "sponsor",
    "dylan": "first_strike",
    "luna": "exposed",
}
ULTIMATE_ACTIONS = {
    "soul": "lethal_slash",
    "dawn": "investment_ultimate",
    "dylan": "ambush",
    "luna": "meteor_shower",
}


def _fraction_text(value: Any) -> str:
    return f"{value.numerator}/{value.denominator}"


def _log_choice(battle: Phase1Battle, actor_id: str, target_id: str,
                selection: str, **details: Any) -> None:
    battle._emit("target.selected", "system.ally_target", actor_id, target_id,
                 ["domain.targeting", "target.enemy"],
                 amount={"selection": selection, **details})


def choose_single_enemy_target(battle: Phase1Battle, actor_id: str) -> str:
    """Apply the rating policy: 25/50/50 relative weights for target strategy."""
    living = battle._living_ids("enemy")
    if not living:
        raise ValueError("There is no living enemy to target")
    rng = battle.rng
    draw = rng.randint(1, sum(SINGLE_TARGET_WEIGHTS.values()))
    if draw <= 25:
        strategy = "random"
        tied = living
    elif draw <= 75:
        strategy = "lowest_hp"
        minimum = min(battle.units[uid].current_hp for uid in living)
        tied = [uid for uid in living if battle.units[uid].current_hp == minimum]
    else:
        strategy = "highest_hp"
        maximum = max(battle.units[uid].current_hp for uid in living)
        tied = [uid for uid in living if battle.units[uid].current_hp == maximum]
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
    chosen = battle.rng.choice(tied)
    _log_choice(battle, actor_id, chosen, "blast_max_targets",
                target_counts=scores, tied_candidates=tied)
    return chosen


def _weighted_action(battle: Phase1Battle, actor_id: str,
                     profile: dict[str, int]) -> str:
    can_skill = battle.skill_points > 0 and actor_id in battle.units
    character = battle.units[actor_id].spec.character
    can_skill = can_skill and character in SKILL_ACTIONS
    eligible = [("basic", profile["basic"])]
    if can_skill:
        eligible.append(("skill", profile["skill"]))
    total = sum(weight for _, weight in eligible)
    draw = battle.rng.randint(1, total)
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


def _use_ultimate(battle: Phase1Battle, actor_id: str,
                  profile: dict[str, int]) -> None:
    actor = battle.units[actor_id]
    action = ULTIMATE_ACTIONS.get(actor.spec.character)
    if action is None or actor.energy < actor.spec.ultimate_cost:
        return
    roll = battle.rng.randint(1, 100)
    use = roll <= profile["ultimate"]
    battle._emit("ultimate.check", "system.rating_policy", actor_id, None,
                 ["domain.resource", "domain.random"],
                 amount={"chance_percent": profile["ultimate"], "roll": roll,
                         "range": [1, 100], "used": use})
    if not use:
        return
    target_id = None
    if action == "investment_ultimate":
        target_id = _highest_attack_ally(battle, actor_id)
    elif action == "ambush":
        target_id = None
    battle.act(actor_id, action, target_id=target_id)


def _highest_attack_ally(battle: Phase1Battle, actor_id: str) -> str:
    living = battle._living_ids("ally")
    highest = max(battle.units[uid].spec.stats.attack for uid in living)
    tied = [uid for uid in living if battle.units[uid].spec.stats.attack == highest]
    target = battle.rng.choice(tied)
    battle._emit("target.selected", "system.ally_support_target", actor_id, target,
                 ["domain.targeting", "target.ally"],
                 amount={"selection": "highest_attack", "tied_candidates": tied})
    return target


def _perform_ally_turn(battle: Phase1Battle, actor_id: str,
                       profile: dict[str, int]) -> None:
    if not battle.start_turn(actor_id):
        return
    actor = battle.units[actor_id]
    _use_ultimate(battle, actor_id, profile)
    choice = _weighted_action(battle, actor_id, profile)
    character = actor.spec.character

    if choice == "skill" and character == "soul":
        # Enhance is free and repeatable within the turn; use available SP,
        # then make the Basic Attack that consumes the enhancement.
        while battle.skill_points > 0:
            battle.act(actor_id, "enhance")
        target_id = None
        if actor.enhance_stacks < 5:
            target_id = choose_blast_center(battle, actor_id) if actor.enhance_stacks >= 3 else choose_single_enemy_target(battle, actor_id)
        battle.act(actor_id, "basic", target_id=target_id)
        return

    if choice == "skill" and character == "dawn":
        target_id = _highest_attack_ally(battle, actor_id)
        battle.act(actor_id, "sponsor", target_id=target_id)
        return
    if choice == "skill" and character == "dylan":
        battle.act(actor_id, "first_strike",
                   target_id=choose_single_enemy_target(battle, actor_id))
        return
    if choice == "skill" and character == "luna":
        battle.act(actor_id, "exposed")
        return

    if character == "dylan":
        target_id = choose_blast_center(battle, actor_id)
    elif character in {"soul", "dawn"}:
        target_id = choose_single_enemy_target(battle, actor_id)
    else:
        target_id = None
    battle.act(actor_id, "basic", target_id=target_id)


def run_weighted_battle(allies: Iterable[UnitSpec], grunt_kinds: Iterable[str],
                        profile_name: str, *, seed: int,
                        max_turns: int = 10000) -> dict[str, Any]:
    """Run one Phase 1 battle under one approved weighted action profile.

    Returns raw HP-loss attribution by damaging actor and the event trace.
    Support attribution and quota scoring are deliberately left to the
    counterfactual HPI layer.
    """
    if profile_name not in TEST_PROFILES:
        raise ValueError(f"Unknown test profile: {profile_name}")
    profile = TEST_PROFILES[profile_name]
    battle = Phase1Battle(allies, phase1_grunts(grunt_kinds), seed=seed)
    completed_turns = 0

    while battle.outcome is None and completed_turns < max_turns:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        if len(ready) == 1:
            actor_id = ready[0]
        else:
            actor_id = battle.rng.choice(ready)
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
        "state": battle.state(),
        "events": battle.events,
    }


def run_grunt_suite(allies: Iterable[UnitSpec], grunt_kinds: Iterable[str],
                    seeds: Iterable[int]) -> list[dict[str, Any]]:
    """Run all three approved action profiles over a caller-supplied seed set."""
    roster = list(allies)
    kinds = list(grunt_kinds)
    seed_list = list(seeds)
    if not seed_list:
        raise ValueError("Provide at least one seed for repeated trials")
    return [
        run_weighted_battle(roster, kinds, profile_name, seed=seed)
        for profile_name in TEST_PROFILES
        for seed in seed_list
    ]
