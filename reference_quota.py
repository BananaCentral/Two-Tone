"""Calculate Base Mechanics HPI quotas with seeded Phase 1 battles."""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
import random
from typing import Any, Iterable

from enemy_controller import Phase1Battle, phase1_enemies, run_enemy_turn
from rating_runner import (
    DEFAULT_SEEDS,
    QUOTA_MULTIPLIER_QUARTERS,
    TEST_PROFILES,
    choose_single_enemy_target,
    quota_face_value,
)
from two_tone import Stats, UnitSpec, round_value


def reference_team() -> list[UnitSpec]:
    """Four identical Base Mechanics units with independent IDs."""
    stats = Stats(100, 20, 4, 4, 20)
    return [UnitSpec(f"reference_{i}", f"Reference {i}", "ally", stats,
                     character="reference", basic_damage_type="true",
                     basic_multiplier_quarters=QUOTA_MULTIPLIER_QUARTERS["basic"])
            for i in range(1, 5)]


def _reference_hit(battle: Phase1Battle, actor_id: str, category: str,
                   quotas: dict[str, int], uses: dict[str, int]) -> None:
    actor = battle.units[actor_id]
    target_id = choose_single_enemy_target(battle, actor_id)
    value = quota_face_value(actor.spec.stats.attack, category)
    quotas[actor_id] += value
    uses[category] += 1
    event_id = battle._emit(
        "quota.contributed", f"base_mechanics.{category}", actor_id, target_id,
        ["metric.hpi_quota"],
        amount={"face_value": value, "ability_category": category,
                "multiplier_quarters": QUOTA_MULTIPLIER_QUARTERS[category]})
    # A single target carries the shape-averaged scalar for the reference
    # battle's timeline. The quota itself is recorded before HP caps.
    battle._attack(
        actor, [target_id], "true", QUOTA_MULTIPLIER_QUARTERS[category],
        mechanic_id=f"base_mechanics.{category}", distribution="full",
        target_shape="single", trigger_follow_up=False, caused_by=[event_id])


def run_reference_battle(grunt_kinds: Iterable[str], profile_name: str, *,
                         seed: int, max_turns: int = 10000,
                         reference_runes=None) -> dict[str, Any]:
    """Run one reference battle and return its face-value quota contributions."""
    if profile_name not in TEST_PROFILES:
        raise ValueError(f"Unknown test profile: {profile_name}")
    profile = TEST_PROFILES[profile_name]
    team = reference_team()
    if reference_runes is not None:
        from runes import equip_runes
        team = [equip_runes(unit, reference_runes).unit for unit in team]
    battle = Phase1Battle(team, phase1_enemies(grunt_kinds), seed=seed, compact_events=True)
    battle.action_rng = random.Random(seed + 1_000_003)
    battle.target_rng = random.Random(seed + 2_000_033)
    battle.tie_rng = random.Random(seed + 3_000_091)
    quotas = {unit.unit_id: 0 for unit in team}
    uses = {category: 0 for category in QUOTA_MULTIPLIER_QUARTERS}
    turns = 0

    while battle.outcome is None and turns < max_turns:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        # Reference Ultimates use the same opportunity timing as characters.
        for uid in battle.formation["ally"]:
            actor = battle.units[uid]
            if battle.outcome is not None:
                break
            if actor.alive and not actor.stunned_turns and actor.energy >= actor.spec.ultimate_cost:
                if battle.action_rng.randint(1, 100) <= profile["ultimate"]:
                    battle._change_energy(actor, -actor.spec.ultimate_cost,
                                          "base_mechanics.ultimate")
                    _reference_hit(battle, uid, "ultimate", quotas, uses)
        if battle.outcome is not None:
            break
        ready = [uid for uid, unit in battle.units.items()
                 if unit.alive and unit.action_progress >= 1]
        if not ready:
            continue
        actor_id = ready[0] if len(ready) == 1 else battle.tie_rng.choice(ready)
        if battle.units[actor_id].spec.side == "enemy":
            run_enemy_turn(battle, actor_id)
        elif battle.start_turn(actor_id):
            actor = battle.units[actor_id]
            # Every started, non-stunned turn earns the passive quota, even
            # if the ultimate has already ended the battle.
            if battle.outcome is None:
                _reference_hit(battle, actor_id, "passive", quotas, uses)
            else:
                value = quota_face_value(actor.spec.stats.attack, "passive")
                quotas[actor_id] += value
                uses["passive"] += 1
                battle._emit("quota.contributed", "base_mechanics.passive",
                             actor_id, None, ["metric.hpi_quota"],
                             amount={"face_value": value, "ability_category": "passive",
                                     "multiplier_quarters": QUOTA_MULTIPLIER_QUARTERS["passive"]})
            if battle.outcome is None:
                basic_weight = profile["basic"]
                skill_weight = profile["skill"] if battle.skill_points > 0 else 0
                draw = battle.action_rng.randint(1, basic_weight + skill_weight)
                category = "basic" if draw <= basic_weight else "skill"
                if category == "skill":
                    battle._change_sp(-1, "base_mechanics.skill", actor_id)
                _reference_hit(battle, actor_id, category, quotas, uses)
                battle._change_energy(actor, 10 if category == "basic" else 20,
                                      f"base_mechanics.{category}")
                if category == "basic":
                    battle._change_sp(1, "base_mechanics.basic", actor_id)
            battle.end_turn()
        turns += 1

    return {"profile": profile_name, "seed": seed,
            "outcome": battle.outcome or "turn_limit", "turns": turns,
            "quota_by_member": quotas, "ability_uses": uses}


def run_reference_grunt_suite(grunt_kinds: Iterable[str],
                              seeds: Iterable[int] = DEFAULT_SEEDS, *, executor=None) -> dict[str, Any]:
    """Average the reference team's face-value quota across paired profiles."""
    kinds, seed_list = list(grunt_kinds), list(seeds)
    if not seed_list or len(seed_list) != len(set(seed_list)):
        raise ValueError("Provide a nonempty set of unique seeds")
    exact_profile_quotas: list[Fraction] = []
    profiles: dict[str, Any] = {}
    for name in TEST_PROFILES:
        total = 0
        uses = {category: 0 for category in QUOTA_MULTIPLIER_QUARTERS}
        results = (executor.reference(kinds, name, seed_list) if executor else
                   (run_reference_battle(kinds, name, seed=seed) for seed in seed_list))
        for seed, result in zip(seed_list, results):
            if result["outcome"] == "turn_limit":
                raise RuntimeError(f"Reference battle exceeded turn limit at {name}, seed {seed}")
            total += sum(result["quota_by_member"].values())
            for category, count in result["ability_uses"].items():
                uses[category] += count
        mean = Fraction(total, 4 * len(seed_list))
        exact_profile_quotas.append(mean)
        profiles[name] = {
            "completed_battles": len(seed_list),
            "mean_face_value_per_member": round_value(mean),
            "exact_mean": f"{mean.numerator}/{mean.denominator}",
            "ability_uses": uses,
        }
    quota = sum(exact_profile_quotas, Fraction(0)) / len(exact_profile_quotas)
    return {"grunt_kinds": kinds, "seed_set": seed_list, "profiles": profiles,
            "hpi_quota": round_value(quota),
            "exact_quota": f"{quota.numerator}/{quota.denominator}"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grunts", "--enemies", dest="grunts", nargs="+", required=True,
                        choices=("monkey", "goblin", "slime", "tiger", "unicorn", "bear"))
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--start-seed", type=int, default=0)
    args = parser.parse_args()
    if args.seed_count < 1:
        parser.error("--seed-count must be positive")
    seeds = range(args.start_seed, args.start_seed + args.seed_count)
    print(json.dumps(run_reference_grunt_suite(args.grunts, seeds), indent=2))
