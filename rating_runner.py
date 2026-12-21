"""Seeded battle and benchmark-policy runner for Two-Tone Phase 1."""

from __future__ import annotations

from math import sqrt
import random
from typing import Any, Iterable

from enemy_controller import Phase1Battle, phase1_enemies, run_enemy_turn
from two_tone import UnitSpec, _cy_state, blast_target_options


TEST_PROFILES = {
    "basic_focused": {"basic": 75, "skill": 25, "ultimate": 25},
    "skill_focused": {"basic": 25, "skill": 75, "ultimate": 75},
    "balanced": {"basic": 50, "skill": 50, "ultimate": 50},
}
DEFAULT_SEEDS = tuple(range(10))

SINGLE_TARGET_WEIGHTS = {"lowest_hp": 50, "highest_hp": 30, "random": 20}
SOUL_ENHANCE_WEIGHTS = {1: 40, 3: 30, 5: 20}

SKILL_ACTIONS = {
    "shade": "eclipse",
    "aurora": "radiant_glow",
    "angel": "tidal_wave",
    "soul": "enhance",
    "dawn": "sponsor",
    "dylan": "first_strike",
    "luna": "exposed",
    "logan": "blood_shield",
    "tsunade": "body_slam",
    "lily": "arcane_acid",
}
ULTIMATE_ACTIONS = {
    "shade": "desolated_prison",
    "aurora": "prismatic_field",
    "angel": "monsoon_spring",
    "soul": "lethal_slash",
    "dawn": "investment_ultimate",
    "dylan": "ambush",
    "luna": "meteor_shower",
    "logan": "blood_thirst",
    "tsunade": "thrash",
    "lily": "primordial_energy",
}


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
    if battle.minimal_events:
        battle._emit("target.selected", "system.ally_target", actor_id, chosen, [])
    else:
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
    counts, centers = blast_target_options(tuple(order), tuple(living))
    scores = dict(counts)
    tied = list(centers)
    chosen = battle.target_rng.choice(tied)
    _log_choice(battle, actor_id, chosen, "blast_max_targets",
                target_counts=scores, tied_candidates=tied)
    return chosen


def _weighted_action(battle: Phase1Battle, actor_id: str,
                     profile: dict[str, int]) -> str:
    can_skill = battle.skill_points > 0 and actor_id in battle.units
    character = battle.units[actor_id].spec.character
    can_skill = can_skill and character in SKILL_ACTIONS
    if character == "aurora" and battle.units[actor_id].cosmic_veil_stacks:
        can_skill = True
    if character == "shade" and battle.units[actor_id].desolated_prison_turns:
        return "skill"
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
                 amount=(None if battle.minimal_events else
                         {"weights": dict(eligible), "draw": draw,
                          "draw_range": [1, total], "selected": selected}))
    return selected



def _weighted_soul_enhances(battle: Phase1Battle, actor_id: str) -> int:
    """Roll only affordable counts, retaining each option's original weight."""
    eligible = {count: weight for count, weight in SOUL_ENHANCE_WEIGHTS.items()
                if count <= min(battle.skill_points, 5 - battle.units[actor_id].enhance_stacks)}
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
                  profile: dict[str, int], dawn_target_policy="highest_attack") -> bool:
    actor = battle.units[actor_id]
    action = ULTIMATE_ACTIONS.get(actor.spec.character)
    if (not actor.alive or actor.stunned_turns or action is None
            or actor.energy < actor.spec.ultimate_cost):
        return False
    if action == "investment_ultimate" and not any(
            uid != actor_id for uid in battle._living_ids(actor.spec.side)):
        return False
    roll = battle.action_rng.randint(1, 100)
    use = roll <= profile["ultimate"]
    battle._emit("ultimate.check", "system.rating_policy", actor_id, None,
                 ["domain.resource", "domain.random"],
                 amount=(None if battle.minimal_events else
                         {"chance_percent": profile["ultimate"], "roll": roll,
                          "range": [1, 100], "used": use}))
    if not use:
        return False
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
    return True


def check_all_ultimates(battle: Phase1Battle, profile: dict[str, int],
                        dawn_target_policy="highest_attack") -> bool:
    """Check each eligible character once at a turn boundary in formation order."""
    changed = False
    if battle.minimal_events and not battle._energy_ready_allies:
        return False
    if battle.outcome is not None:
        return False
    for uid in battle.formation["ally"]:
        # Energy can change while an earlier ally's Ultimate resolves.
        if battle.minimal_events and uid not in battle._energy_ready_allies:
            continue
        if _use_ultimate(battle, uid, profile, dawn_target_policy):
            changed = True
            if battle.outcome is not None:
                break
    return changed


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
    if choice == "skill" and character == "shade":
        battle.act(actor_id, "eclipse")
        return
    if choice == "skill" and character == "aurora":
        battle.act(actor_id, "radiant_glow")
        return
    if choice == "skill" and character == "angel":
        target = (choose_blast_center(battle, actor_id) if actor.tidal_wave_mode == 1
                  else choose_single_enemy_target(battle, actor_id) if actor.tidal_wave_mode == 2 else None)
        battle.act(actor_id, "tidal_wave", target_id=target)
        return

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
    elif character in {"soul", "dawn", "tsunade", "angel"}:
        target_id = choose_single_enemy_target(battle, actor_id)
    else:
        target_id = None
    battle.act(actor_id, "basic", target_id=target_id)


def _run_battle_loop(battle, profile, max_turns, dawn_target_policy):
    completed_turns = 0

    while battle.outcome is None and completed_turns < max_turns:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        changed = check_all_ultimates(battle, profile, dawn_target_policy)
        if battle.outcome is not None:
            break
        if changed:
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

    return completed_turns


def _try_native_lily_enemies(allies, kinds, profile, seed, max_turns, snapshot=False):
    """Use the native kernel only for the currently verified matchups."""
    if (not _cy_state or not allies or len(allies) > 8 or not kinds
            or len(kinds) > 8 or any(kind not in {"monkey", "goblin", "slime", "tiger", "unicorn", "bear"} for kind in kinds)
            or type(max_turns) is not int or not 0 <= max_turns <= 10_000_000):
        return None
    from dataclasses import replace
    from two_tone import (lily_spec, dawn_spec, tsunade_spec, angel_spec, soul_spec, dylan_spec, logan_spec, luna_spec, aurora_spec, shade_spec, round_ratio, _prepare_rune_spec,
                          _critical_multiplier_for)
    from balance_parameters import CHARACTER_TUNING, RUNE_TUNING
    from rune_combat import _scaled_rune_value
    tuning = CHARACTER_TUNING["lily"]
    if any(type(value) is not int for value in (
            profile["basic"], profile["skill"], profile["ultimate"],
            *(tuning[key] for key in ("basic_quarters", "skill_quarters", "ultimate_quarters",
                                      "magical_penetration", "shred")))):
        return None
    if CHARACTER_TUNING["dylan"] != dict(basic_quarters=2, critical_boost=5, critical_turns=2,
            critical_max_stacks=4, first_strike_marked_quarters=4, first_strike_unmarked_quarters=8,
            ultimate_quarters=5, execute_threshold=10, critical_execute_threshold=15):
        return None
    if (CHARACTER_TUNING["logan"] != dict(basic_quarters=2, ultimate_quarters=5, siphon=15,
            empowered_siphon=20, siphon_turns=2, taunt=25, taunt_turns=3)
            or sum(s.character == "logan" for s in allies) > 1):
        return None
    if (CHARACTER_TUNING["luna"] != dict(basic_quarters=3, skill_quarters=4,
            exposed_vulnerability=20, meteor_quarters=2)
            or sum(s.character == "luna" for s in allies) > 1):
        return None
    if (CHARACTER_TUNING["aurora"] != dict(basic_quarters=2, veil_stacks=3, glow_percent=1,
            glow_max=10, glow_turns=2, field_attack=25, field_turns=3, advance=25, ultimate_cost=110)
            or sum(s.character == "aurora" for s in allies) > 1):
        return None
    if (CHARACTER_TUNING["shade"] != dict(basic_quarters=1, proc_boost=25, delay_chance=20,
            delay=25, heal=10, party_energy=5, skill_energy=10, desolated_prison_turns=2, ultimate_cost=120)
            or sum(s.character == "shade" for s in allies) > 1):
        return None
    factories = {"lily": lily_spec, "dawn": dawn_spec, "tsunade": tsunade_spec, "angel": angel_spec,
                 "soul": soul_spec, "dylan": dylan_spec, "logan": logan_spec, "luna": luna_spec,
                 "aurora": aurora_spec, "shade": shade_spec}
    for spec in allies:
        if spec.character not in factories:
            return None
        base = factories[spec.character](spec.unit_id)
        if replace(spec, stats=base.stats, rune_set_strengths=()) != base:
            return None
        if any(name not in {"sharpness", "armored_assault", "eternal_sun", "dark_matter",
                            "amplify", "recycle", "unity", "aftermath", "thorns"} or strength not in (50, 100)
               for name, strength in spec.rune_set_strengths):
            return None
    enemies = phase1_enemies(kinds)
    specs = (*allies, *enemies)
    if len({spec.unit_id for spec in specs}) != len(specs):
        return None
    try:
        from _twotone_native_core import run_lily_enemy_battle
    except ImportError:
        return None
    enemy_kinds = {"monkey": 1, "goblin": 2, "slime": 3, "tiger": 4, "unicorn": 5, "bear": 6}
    rows = []
    prepared_specs = []
    for original in specs:
        s, _ = _prepare_rune_spec(original, RUNE_TUNING["sharpness"]["critical_chance"])
        prepared_specs.append(s)
        sharpness = s.sharpness_strength
        critical = _critical_multiplier_for(sharpness, RUNE_TUNING["sharpness"]["critical_damage"])
        attack = s.stats.attack
        armor_n, armor_d, armor_offset = 1, 1, 0
        strength = s.armored_assault_strength
        if strength in (50, 100):
            values = RUNE_TUNING["armored_assault"]
            multiplier = values["defense_multiplier_halves" if strength == 100
                                else "two_piece_defense_multiplier_halves"]
            budget = values["budget_per_damage_point"]
            armor_offset = (s.stats.physical_defense + s.stats.magical_defense) * multiplier * budget
            armor_n = 2 * values["attack_budget_per_point"]
            armor_d = 2 * budget
            attack = round_ratio(armor_offset + attack * armor_n, armor_d)
        strengths = dict(s.rune_set_strengths)
        sun = strengths.get("eternal_sun", 0)
        dark = strengths.get("dark_matter", 0)
        sun_energy = (_scaled_rune_value(RUNE_TUNING["eternal_sun"]["energy"], sun, False)
                      if sun else 0)
        delay = (_scaled_rune_value(RUNE_TUNING["dark_matter"]["delay"], dark, True)
                 if dark else 0)
        if int(delay) != delay:
            return None
        extra = {}
        for name, field in (("amplify", "basic_amplification"), ("recycle", "skill_points"),
                            ("unity", "advance")):
            strength = strengths.get(name, 0)
            value = _scaled_rune_value(RUNE_TUNING[name][field], strength,
                                       field in {"basic_amplification", "advance"}) if strength else 0
            if name == "unity":
                value *= 4  # Native progress uses quarter percentage points.
            if int(value) != value:
                return None
            extra[name] = int(value)
            extra[name + "_cd"] = RUNE_TUNING[name]["cooldown"]
        for name, field in (("aftermath", "echo"), ("thorns", "shield"), ("thorns", "reflect")):
            strength = strengths.get(name, 0)
            value = (_scaled_rune_value(RUNE_TUNING[name][field], strength, True)
                     if strength else 0)
            extra[name + "_" + field] = round(value * 4)
        extra["aftermath_cd"] = RUNE_TUNING["aftermath"]["cooldown"]
        extra["thorns_cd"] = RUNE_TUNING["thorns"]["cooldown"]
        if RUNE_TUNING["amplify"]["max_stacks"] != 3:
            return None
        rows.append(dict(**extra, sun_energy=sun_energy, sun_cooldown=RUNE_TUNING["eternal_sun"]["cooldown"],
                         dark_delay=int(delay), kind=7 if s.character == "dawn" else 8 if s.character == "tsunade" else 9 if s.character == "angel" else 10 if s.character == "soul" else 11 if s.character == "dylan" else 12 if s.character == "logan" else 13 if s.character == "luna" else 14 if s.character == "aurora" else 15 if s.character == "shade" else enemy_kinds.get(s.character, 0),
                         hp=s.stats.hp, attack=attack, target_attack=s.stats.attack,
                         armor_n=armor_n, armor_d=armor_d, armor_offset=armor_offset, physical=s.stats.physical_defense,
                         magical=s.stats.magical_defense,
                         speed=round_ratio(s.stats.speed * (100 + s.starting_speed_boost_percent), 100),
                         base_speed=s.stats.speed, speed_boost=s.starting_speed_boost_percent,
                         fortified=s.starting_fortified_percent,
                         critical_quarters=round(s.stats.critical_chance * 4),
                         critical_n=critical.numerator, critical_d=critical.denominator,
                         ally=s.side == "ally", cost=s.ultimate_cost,
                         starting_energy=round_ratio(original.ultimate_cost * 40, 100)))
    cycle = round_ratio(sum(s.stats.speed for s in allies), len(allies))
    try:
        result = run_lily_enemy_battle(rows, cycle, seed, max_turns, profile, tuning,
                                       CHARACTER_TUNING["dawn"], CHARACTER_TUNING["tsunade"],
                                       CHARACTER_TUNING["angel"], CHARACTER_TUNING["soul"], snapshot)
        if snapshot and result is not None:
            from _twotone_native_core import format_plain_snapshot
            return format_plain_snapshot(result, prepared_specs, cycle, sum(s.character == "dawn" for s in allies))
        return result
    except (OverflowError, ValueError):
        # Unusual tuning or timeline values can exceed the native bounds.
        return None


def run_weighted_battle(allies: Iterable[UnitSpec], grunt_kinds: Iterable[str],
                        profile_name: str, *, seed: int,
                        max_turns: int = 10000, include_events: bool = False,
                        include_state: bool = False,
                        dawn_target_policy: str = "highest_attack",
                        outcome_only: bool = False,
                        ) -> dict[str, Any]:
    """Run one Phase 1 battle under one approved weighted action profile.

    Returns the outcome and optional state or event trace.
    """
    if profile_name not in TEST_PROFILES:
        raise ValueError(f"Unknown test profile: {profile_name}")
    if dawn_target_policy not in ("highest_attack", "other_ally", "lowest_energy"):
        raise ValueError("Unknown Dawn Ultimate targeting policy")
    allies, grunt_kinds = tuple(allies), tuple(grunt_kinds)
    profile = TEST_PROFILES[profile_name]
    compact = bool(outcome_only and not include_events)
    if include_state and not include_events and dawn_target_policy == "highest_attack":
        native = _try_native_lily_enemies(allies, grunt_kinds, profile, seed, max_turns, snapshot=True)
        if native is not None:
            outcome, completed_turns, state = native
            return {"profile": profile_name, "seed": seed, "outcome": outcome,
                    "completed_turns": completed_turns, "state": state, "events": None}
    if compact and not include_state and dawn_target_policy != "lowest_energy":
        native = _try_native_lily_enemies(allies, grunt_kinds, profile, seed, max_turns)
        if native is not None:
            outcome, completed_turns = native
            return {"profile": profile_name, "seed": seed, "outcome": outcome,
                    "completed_turns": completed_turns, "state": None, "events": None}
    battle = Phase1Battle(allies, phase1_enemies(grunt_kinds), seed=seed,
                          compact_events=compact, minimal_events=compact)
    # Independent streams keep action-policy draws from shifting enemy and
    # target draws. The same seed set can be paired across the three profiles.
    stream = _cy_state.NativeRandom if compact and _cy_state else random.Random
    battle.action_rng = stream(seed + 1_000_003)
    battle.target_rng = stream(seed + 2_000_033)
    battle.tie_rng = stream(seed + 3_000_091)
    # The compiled engine uses a C-typed turn counter. The reference loop
    # remains available for Python-only runs and unusually large limits.
    try:
        from _twotone_cy_math import run_battle_loop
    except ImportError:
        run_battle_loop = _run_battle_loop
    completed_turns = run_battle_loop(battle, profile, max_turns, dawn_target_policy)

    return {
        "profile": profile_name,
        "seed": seed,
        "outcome": battle.outcome or "turn_limit",
        "completed_turns": completed_turns,
        "state": battle.state() if include_state else None,
        "events": battle.events if include_events else None,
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
        win_rate = 100 * wins / count if count else 0.0
        profiles[profile_name] = {
            "completed_battles": count,
            "incomplete_battles": len(trials) - count,
            "wins": wins,
            "losses": count - wins,
            "win_rate_percent": round(win_rate, 2),
            "win_rate_95_percent_wilson_interval": (
                [round(value, 2) for value in interval]
                if (interval := _wilson_interval(wins, count)) is not None else None),
            "mean_turns": round(sum(row["completed_turns"] for row in completed) / count, 2)
                if count else 0.0,
        }
        if include_trials:
            profiles[profile_name]["trials"] = trials

    return {
        "seed_set": seed_list,
        "paired_profiles": True,
        "profiles": profiles,
        "rating_status": "win_rate",
    }

