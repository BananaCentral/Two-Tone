"""Seeded Phase 1 enemy behavior for the Two-Tone battle engine.

Use Phase1Battle for battles containing Monkey, Goblin, or Slime. Ally turns
remain under controller/player control; resolve each enemy turn with
run_enemy_turn().
"""

from __future__ import annotations

import random
from fractions import Fraction
from functools import lru_cache
from typing import Iterable

from two_tone import Battle, Stats, UnitSpec, UnitState, _cy_state, blast_target_options, round_value

_BASIC_CATEGORIES = (("basic", 60),)
_SPECIAL_CATEGORIES = (("basic", 60), ("special", 30))
_BEAR_CATEGORIES = (*_SPECIAL_CATEGORIES, ("ultimate", 10))
_ENEMY_CATEGORIES = {
    "monkey": (_BASIC_CATEGORIES, 60), "goblin": (_BASIC_CATEGORIES, 60),
    "slime": (_BASIC_CATEGORIES, 60), "tiger": (_SPECIAL_CATEGORIES, 90),
    "unicorn": (_SPECIAL_CATEGORIES, 90), "bear": (_BEAR_CATEGORIES, 100),
}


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


def tiger_spec(unit_id: str = "tiger") -> UnitSpec:
    return UnitSpec(unit_id, "Tiger", "enemy", Stats(200, 60, 6, 6, 40),
                    character="tiger", basic_damage_type="physical",
                    basic_multiplier_quarters=3, starting_speed_boost_percent=50)


def unicorn_spec(unit_id: str = "unicorn") -> UnitSpec:
    return UnitSpec(unit_id, "Unicorn", "enemy", Stats(150, 30, 6, 10, 60),
                    character="unicorn", basic_damage_type="magical",
                    basic_multiplier_quarters=3, starting_fortified_percent=25)


def bear_spec(unit_id: str = "bear") -> UnitSpec:
    return UnitSpec(unit_id, "Bear", "enemy", Stats(450, 75, 9, 9, 45),
                    character="bear", basic_damage_type="physical",
                    defense_ignore_percent=25)


def phase1_enemies(kinds: Iterable[str]) -> list[UnitSpec]:
    """Build an explicitly ordered formation of any Phase 1 enemy."""
    return list(_phase1_enemy_specs(tuple(kinds)))


@lru_cache(maxsize=128)
def _phase1_enemy_specs(kinds: tuple[str, ...]) -> tuple[UnitSpec, ...]:
    """Reuse immutable specifications; battle state is always created separately."""
    factories = {"monkey": monkey_spec, "goblin": goblin_spec, "slime": slime_spec,
                 "tiger": tiger_spec, "unicorn": unicorn_spec, "bear": bear_spec}
    result = []
    for index, kind in enumerate(kinds, start=1):
        key = kind.lower()
        if key not in factories:
            raise ValueError(f"Unknown Phase 1 enemy: {kind}")
        result.append(factories[key](f"{key}_{index}"))
    if not result:
        raise ValueError("An enemy formation must not be empty")
    return tuple(result)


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
                 *, seed: int = 0, compact_events: bool = False,
                 minimal_events: bool = False):
        self.compact_events = compact_events
        self.minimal_events = minimal_events and compact_events
        self.seed = seed
        stream = _cy_state.NativeRandom if self.minimal_events and _cy_state else random.Random
        self.rng = stream(seed)
        self.mechanic_rng = stream(seed + 4_000_099)
        self.critical_rng = stream(seed + 5_000_123)
        super().__init__(allies, enemies)
        self._emit("random.seeded", "system.random", None, None,
                   ["domain.random"],
                   amount={"seed": seed, "generator": "python_random"})
        for uid in self.formation["enemy"]:
            unit = self.units[uid]
            if unit.spec.character == "tiger":
                self._emit("status.applied", "tiger.swift", uid, uid,
                           ["domain.status", "effect.buff", "effect.speed_boost"],
                           amount={"percent": 50, "permanent": True,
                                   "effective_speed": unit.effective_speed})
            elif unit.spec.character == "unicorn":
                self._emit("status.applied", "unicorn.force_field", uid, uid,
                           ["domain.status", "effect.buff", "effect.fortified"],
                           amount={"percent": 25, "permanent": True})
            elif unit.spec.character == "bear":
                self._emit("passive.active", "bear.sharp_claws", uid, uid,
                           ["trigger.passive"],
                           amount={"defense_ignore_percent": 25, "permanent": True})


    def _basic(self, actor: UnitState, target_id: str | None, *, caused_by=None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_basic_fast(self, actor, target_id, caused_by=caused_by)
        if actor.spec.character in {"tiger", "unicorn"}:
            targets = self._enemy_blast_targets(target_id)
            self._attack(actor, targets, actor.spec.basic_damage_type, 3,
                         mechanic_id=f"{actor.spec.character}.basic_attack",
                         distribution="full", target_shape="blast")
        else:
            super()._basic(actor, target_id, caused_by=caused_by)

    def _enemy_blast_targets(self, primary: str | None) -> list[str]:
        living = self._living_ids("ally")
        if primary not in living:
            raise ValueError("Enemy Blast requires a living ally target")
        order = self.formation["ally"]
        index = order.index(primary)
        return [uid for uid in order[max(0, index - 1):index + 2] if uid in living]

    def enemy_special(self, actor: UnitState, target_id: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_enemy_special_fast(self, actor, target_id)
        kind = actor.spec.character
        target_id = self.resolve_taunt(actor.spec.unit_id, target_id, "blast")
        targets = self._enemy_blast_targets(target_id)
        damage_type = "magical" if kind == "unicorn" else "physical"
        start = len(self._event_log) if kind == "unicorn" else None
        action = self._attack(actor, targets, damage_type, 4,
                              mechanic_id=f"{kind}.special_attack",
                              distribution="full", target_shape="blast")
        if kind == "tiger" and actor.alive:
            self.apply_attack_boost(actor.spec.unit_id, 10, actor.spec.unit_id, maximum_stacks=5)
        elif kind == "unicorn":
            # Heal is based on actual HP removed across all targets.
            damage = sum(e["amount"]["applied"] for e in self._event_log[start:]
                         if e["event_type"] == "health.damage" and
                         e["mechanic_id"] == "unicorn.special_attack")
            self.heal_flat(actor.spec.unit_id, round_value(Fraction(damage * 20, 100)),
                           actor.spec.unit_id, "unicorn.special_attack", caused_by=[action])
        elif kind == "bear":
            for uid in targets:
                self.apply_bleed(uid, actor.spec.unit_id, maximum_stacks=2)

    def enemy_ultimate(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_enemy_ultimate_fast(self, actor)
        if actor.spec.character != "bear":
            raise ValueError("Only Bear has a Phase 1 Ultimate")
        targets = self._living_ids("ally")
        if not targets:
            return
        action = self._attack(actor, targets, "physical", 7,
                              mechanic_id="bear.ultimate_attack",
                              distribution="full", target_shape="aoe")
        self.apply_recoil(actor.spec.unit_id, 10, actor.spec.unit_id, caused_by=[action])

    @staticmethod
    def _fraction_text(value: Fraction) -> str:
        return f"{value.numerator}/{value.denominator}"

    def _change_energy(self, unit: UnitState, delta: int, mechanic_id: str,
                       actor_id: str | None = None, caused_by=None) -> None:
        if self._fast_state and _cy_state and isinstance(unit, _cy_state.FastUnitState):
            return _cy_state.enemy_change_energy_fast(self, unit, delta, mechanic_id, actor_id, caused_by)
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
        super()._change_energy(unit, delta, mechanic_id, actor_id, caused_by=caused_by)

    def _attack(self, actor: UnitState, target_ids: list[str], damage_type: str,
                multiplier_quarters: int, *, mechanic_id: str,
                distribution: str, target_shape: str | None = None,
                trigger_follow_up: bool = True,
                caused_by: list[str] | None = None) -> str:
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_attack_fast(self, actor, target_ids, damage_type, multiplier_quarters, mechanic_id=mechanic_id, distribution=distribution, target_shape=target_shape, trigger_follow_up=trigger_follow_up, caused_by=caused_by)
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
                                                action_id, chance=15)
                roll = self._event_log[-1]["amount"]["roll"]
                if roll <= 15:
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
            elif actor.spec.character == "goblin" and actor.alive:
                roll_event = self._passive_roll(actor, target, "goblin.pursuit",
                                                action_id, chance=25)
                roll = self._event_log[-1]["amount"]["roll"]
                if roll <= 25:
                    before = actor.action_progress
                    actor.action_progress += Fraction(1, 2)
                    self._emit(
                        "turn.progress_changed", "goblin.pursuit",
                        actor.spec.unit_id, actor.spec.unit_id,
                        ["domain.turn_order", "effect.buff", "effect.action_advance"],
                        amount={"action_advance_percent": 50,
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
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_passive_roll_fast(self, actor, target, mechanic_id, caused_by, chance=chance)
        roll = self.rng.randint(1, 100)
        return self._emit(
            "chance.rolled", mechanic_id, actor.spec.unit_id, target.spec.unit_id,
            ["trigger.passive", "domain.random"],
            amount={"chance_percent": chance, "roll": roll,
                    "range": [1, 100], "success": roll <= chance},
            caused_by=[caused_by])

    def _apply_passive_stun(self, actor: UnitState, target: UnitState,
                            caused_by: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.enemy_apply_passive_stun_fast(self, actor, target, caused_by)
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
    """Resolve one seeded enemy turn using the tier's eligible categories."""
    if battle._fast_state and _cy_state and isinstance(battle.units.get(unit_id), _cy_state.FastUnitState):
        return _cy_state.enemy_turn_fast(battle, unit_id)
    if battle.outcome is not None:
        return False
    enemy = battle.units[unit_id]
    kind = enemy.spec.character
    if enemy.spec.side != "enemy" or kind not in _ENEMY_CATEGORIES:
        raise ValueError("No Phase 1 behavior defined for this unit")
    if not battle.start_turn(unit_id):
        return False
    categories, total = _ENEMY_CATEGORIES[kind]
    draw = battle.rng.randint(1, total)
    boundary = 0
    selected = "basic"
    for action, weight in categories:
        boundary += weight
        if draw <= boundary:
            selected = action
            break
    if battle.minimal_events and battle.compact_events:
        battle._omit_event()
    else:
        battle._emit("enemy.action_selected", "system.enemy_action", unit_id, None,
                     ["domain.turn_order", "domain.random"],
                     amount={"eligible_categories": [{"action": a, "weight": w} for a, w in categories],
                             "draw": draw, "draw_range": [1, total], "selected_action": selected})
    living = battle._living_ids("ally")
    if not living:
        battle.end_turn()
        return False
    if selected == "ultimate":
        battle.enemy_ultimate(enemy)
        battle.end_turn()
        return True
    if kind in {"tiger", "unicorn"} or (kind == "bear" and selected == "special"):
        order = battle.formation["ally"]
        _, centers = blast_target_options(tuple(order), tuple(living))
        candidates = list(centers)
    else:
        candidates = living
    target_id = battle.rng.choice(candidates)
    if battle.minimal_events and battle.compact_events:
        # Reserve the same event ID without building a discarded payload.
        battle._omit_event()
    else:
        battle._emit("enemy.target_selected", "system.enemy_target", unit_id, target_id,
                     ["domain.targeting", "domain.random"],
                     amount={"eligible_targets": candidates,
                             "selection": "max_blast_targets" if len(candidates) != len(living) else "uniform_random"})
    if selected == "basic":
        battle.act(unit_id, "basic", target_id=target_id)
    else:
        battle.enemy_special(enemy, target_id)
        battle.end_turn()
    return True

