"""Seeded Phase 1 enemy behavior for the Two-Tone battle engine.

Use Phase1Battle for battles containing Monkey, Goblin, or Slime. Ally turns
remain under controller/player control; resolve each enemy turn with
run_enemy_turn().
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Iterable

from two_tone import Battle, Stats, UnitSpec, UnitState


def monkey_spec(unit_id: str = "monkey") -> UnitSpec:
    return UnitSpec(unit_id, "Monkey", "enemy", Stats(100, 20, 4, 4, 20),
                    character="monkey", basic_damage_type="mixed",
                    basic_multiplier_quarters=4)


def goblin_spec(unit_id: str = "goblin") -> UnitSpec:
    return UnitSpec(unit_id, "Goblin", "enemy", Stats(100, 30, 4, 2, 20),
                    character="goblin", basic_damage_type="physical",
                    basic_multiplier_quarters=4)


def slime_spec(unit_id: str = "slime") -> UnitSpec:
    return UnitSpec(unit_id, "Slime", "enemy", Stats(100, 20, 2, 8, 10),
                    character="slime", basic_damage_type="magical",
                    basic_multiplier_quarters=4)


def phase1_grunts(kinds: Iterable[str]) -> list[UnitSpec]:
    """Build a formation from an explicit ordered list of grunt kinds."""
    factories = {
        "monkey": monkey_spec,
        "goblin": goblin_spec,
        "slime": slime_spec,
    }
    result = []
    for index, kind in enumerate(kinds, start=1):
        key = kind.lower()
        try:
            factory = factories[key]
        except KeyError as exc:
            raise ValueError(f"Unknown Phase 1 Grunt: {kind}") from exc
        result.append(factory(f"{key}_{index}"))
    if not result:
        raise ValueError("A Grunt formation must contain at least one enemy")
    return result


class Phase1Battle(Battle):
    """Battle with seeded Phase 1 Grunt passives and enemy-energy suppression."""

    def __init__(self, allies: Iterable[UnitSpec], enemies: Iterable[UnitSpec],
                 *, seed: int = 0):
        self.seed = seed
        self.rng = random.Random(seed)
        super().__init__(allies, enemies)
        self._emit("random.seeded", "system.random", None, None,
                   ["domain.random"],
                   amount={"seed": seed, "generator": "python_random"})

    @staticmethod
    def _fraction_text(value: Fraction) -> str:
        return f"{value.numerator}/{value.denominator}"

    def _change_energy(self, unit: UnitState, delta: int, mechanic_id: str,
                       actor_id: str | None = None) -> None:
        if unit.spec.side == "enemy":
            before = unit.energy
            self._emit("resource.change_suppressed", mechanic_id,
                       actor_id or unit.spec.unit_id, unit.spec.unit_id,
                       ["domain.resource", "target.enemy"],
                       amount={"resource": "ultimate_energy",
                               "requested_delta": delta, "applied_delta": 0,
                               "reason": "enemies_do_not_use_energy"},
                       state_change={"field": "energy", "before": before,
                                     "after": before})
            return
        super()._change_energy(unit, delta, mechanic_id, actor_id)

    def _attack(self, actor: UnitState, target_ids: list[str], damage_type: str,
                multiplier_quarters: int, *, mechanic_id: str,
                distribution: str, target_shape: str | None = None,
                trigger_follow_up: bool = True,
                caused_by: list[str] | None = None) -> str:
        action_id = super()._attack(
            actor, target_ids, damage_type, multiplier_quarters,
            mechanic_id=mechanic_id, distribution=distribution,
            target_shape=target_shape, trigger_follow_up=trigger_follow_up,
            caused_by=caused_by)
        if actor.spec.side != "enemy":
            return action_id

        for target_id in target_ids:
            target = self.units[target_id]
            if actor.spec.character == "monkey":
                roll_event = self._passive_roll(actor, target, "monkey.banana_peel",
                                                action_id, chance=20)
                roll = self.events[-1]["amount"]["roll"]
                if roll <= 20:
                    if not target.alive:
                        self._emit(
                            "status.application_skipped", "monkey.banana_peel",
                            actor.spec.unit_id, target_id,
                            ["domain.status", "effect.debuff", "effect.control"],
                            amount={"reason": "target_no_longer_living",
                                    "duration": 1, "unit": "target_turns"},
                            caused_by=[roll_event])
                    elif target.stunned_turns:
                        self._emit(
                            "status.application_skipped", "monkey.banana_peel",
                            actor.spec.unit_id, target_id,
                            ["domain.status", "effect.debuff", "effect.control"],
                            amount={"reason": "target_already_stunned",
                                    "duration": 1, "unit": "target_turns"},
                            caused_by=[roll_event])
                    else:
                        self._apply_passive_stun(actor, target, roll_event)
            elif actor.spec.character == "goblin":
                roll_event = self._passive_roll(actor, target, "goblin.pursuit",
                                                action_id, chance=20)
                roll = self.events[-1]["amount"]["roll"]
                if roll <= 20:
                    before = actor.action_progress
                    actor.action_progress += 1
                    self._emit(
                        "turn.progress_changed", "goblin.pursuit",
                        actor.spec.unit_id, actor.spec.unit_id,
                        ["domain.turn_order", "effect.buff", "effect.action_advance"],
                        amount={"action_advance_percent": 100,
                                "unit": "turn_progress"},
                        state_change={"field": "action_progress",
                                      "before": self._fraction_text(before),
                                      "after": self._fraction_text(actor.action_progress)},
                        caused_by=[roll_event])
            elif actor.spec.character == "slime":
                if target.alive:
                    self.apply_vulnerability(
                        target_id, 20, 2, actor.spec.unit_id,
                        caused_by=[action_id], mechanic_id="slime.residue")
                else:
                    self._emit(
                        "status.application_skipped", "slime.residue",
                        actor.spec.unit_id, target_id,
                        ["domain.status", "effect.debuff"],
                        amount={"reason": "target_no_longer_living",
                                "vulnerability_percent": 20,
                                "duration": 2, "unit": "target_turns"},
                        caused_by=[action_id])
        return action_id

    def _passive_roll(self, actor: UnitState, target: UnitState, mechanic_id: str,
                      caused_by: str, *, chance: int) -> str:
        roll = self.rng.randint(1, 100)
        return self._emit(
            "chance.rolled", mechanic_id, actor.spec.unit_id, target.spec.unit_id,
            ["trigger.passive", "domain.random"],
            amount={"chance_percent": chance, "roll": roll,
                    "range": [1, 100], "success": roll <= chance},
            caused_by=[caused_by])

    def _apply_passive_stun(self, actor: UnitState, target: UnitState,
                            caused_by: str) -> None:
        before = target.stunned_turns
        target.stunned_turns = 1
        instance_id = self._emit(
            "status.applied", "monkey.banana_peel", actor.spec.unit_id,
            target.spec.unit_id,
            ["domain.status", "effect.debuff", "effect.control",
             "target.ally" if target.spec.side == "ally" else "target.enemy"],
            amount={"duration": 1, "unit": "target_turns"},
            state_change={"field": "stunned_turns", "before": before, "after": 1},
            caused_by=[caused_by],
            duration={"value": 1, "unit": "target_turns",
                      "tick_at": "turn_start", "remaining": 1})
        target.stun_instance_id = instance_id


def run_enemy_turn(battle: Phase1Battle, unit_id: str) -> bool:
    """Resolve one ready Grunt turn. Return False when Stun skips the turn."""
    if battle.outcome is not None:
        return False
    enemy = battle.units[unit_id]
    if enemy.spec.side != "enemy":
        raise ValueError("run_enemy_turn requires an enemy unit")
    if enemy.spec.character not in {"monkey", "goblin", "slime"}:
        raise ValueError("No Phase 1 Grunt behavior is defined for this enemy")
    if not battle.start_turn(unit_id):
        return False

    # Grunts only have a Basic Attack, so their 60/30/10 category weights
    # renormalize to Basic Attack with probability 100%.
    category_draw = battle.rng.randint(1, 60)
    battle._emit(
        "enemy.action_selected", "system.enemy_action", unit_id, None,
        ["domain.turn_order", "domain.random"],
        amount={"eligible_categories": [{"action": "basic", "weight": 60}],
                "draw": category_draw, "draw_range": [1, 60],
                "selected_action": "basic"})

    living_allies = battle._living_ids("ally")
    if not living_allies:
        return False
    target_id = battle.rng.choice(living_allies)
    battle._emit(
        "enemy.target_selected", "system.enemy_target", unit_id, target_id,
        ["domain.targeting", "domain.random", "target.single"],
        amount={"eligible_targets": living_allies,
                "selection": "uniform_random"})
    battle.act(unit_id, "basic", target_id=target_id)
    return True
