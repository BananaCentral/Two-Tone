"""Phase 1 Rune Set combat hooks.

Cooldowns block the next N full turns of the wearer, including stunned turns.
These timing conventions follow the proposed Phase 1 Rune Sets draft.
"""
from fractions import Fraction
from functools import lru_cache
import os
from balance_parameters import RUNE_TUNING

try:
    if os.environ.get("TWOTONE_DISABLE_NATIVE"):
        raise ImportError
    import _twotone_cy_state as _cy_state
except ImportError:
    _cy_state = None


@lru_cache(maxsize=512)
def _scaled_rune_value(value, strength, percentage):
    if percentage:
        from two_tone import round_percent
        return round_percent(Fraction(str(value)) * strength / 100)
    return (value * strength + 50) // 100


COOLDOWNS = {name: values["cooldown"] for name, values in RUNE_TUNING.items()}
_PERCENT_FIELDS = frozenset({"basic_amplification", "shield", "reflect", "advance", "echo", "delay"})


# Public Skill actions that can trigger Eternal Sun.
ETERNAL_SUN_ACTIONS = frozenset({
    "eclipse",
    "enhance", "sponsor", "first_strike", "exposed", "blood_shield", "body_slam", "arcane_acid", "tidal_wave", "radiant_glow",
})


def dark_matter_delay(enemy_count, strength):
    """Count living enemies, including those immune to Dark Matter."""
    tuning = RUNE_TUNING["dark_matter"]
    full = (tuning["delay_single"] if enemy_count == 1 else
            tuning["delay"] if enemy_count <= 3 else tuning["delay_group"])
    return _scaled_rune_value(full, strength, True) if enemy_count else 0


class RuneCombatMixin:
    def __init__(self, *args, **kwargs):
        self.amplify_pending = {}
        self.rune_turns = {}
        self.rune_ready_at = {}
        self.dark_matter_immunity = {}
        super().__init__(*args, **kwargs)
        for uid, unit in self.units.items():
            self.rune_turns[uid] = 0
            self.rune_ready_at[uid] = {}

    def rune_state(self, uid):
        """Return equipped strengths and remaining wearer-turn cooldowns."""
        unit = self.units[uid]
        return {name: {"strength": strength,
                       "cooldown": min(COOLDOWNS[name], max(0, self.rune_ready_at[uid].get(name, 0)
                                                           - self.rune_turns[uid]))}
                for name, strength in unit.spec.rune_set_strengths if name in COOLDOWNS}

    def _rune_strength(self, actor, name):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_rune_strength_fast(self, actor, name)
        return actor.spec._rune_strengths.get(name, 0)

    def _rune_value(self, actor, name, field):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_rune_value_fast(self, actor, name, field)
        strength = self._rune_strength(actor, name)
        value = RUNE_TUNING[name][field]
        return _scaled_rune_value(value, strength, field in _PERCENT_FIELDS)

    def _rune_ready(self, actor, name):
        if self._fast_state and _cy_state:
            result = _cy_state.rune_ready_fast(self, actor, name)
            if result is not NotImplemented:
                return result
        uid = actor.spec.unit_id
        return (self._rune_strength(actor, name) in (50, 100)
                and f"rune.{name}" not in actor.spec.disabled_mechanics
                and self.rune_turns[uid] >= self.rune_ready_at[uid].get(name, 0))

    def _rune_cooldown(self, actor, name, caused_by=None):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_rune_cooldown_fast(self, actor, name, caused_by)
        uid = actor.spec.unit_id
        turns = COOLDOWNS[name]
        self.rune_ready_at[uid][name] = self.rune_turns[uid] + turns + 1
        self._emit("resource.changed", f"rune.{name}", uid, uid,
                   ["domain.resource", "trigger.reaction"],
                   amount={"resource": "rune_cooldown", "set": name,
                           "strength": self._rune_strength(actor, name),
                           "turns": turns, "ready_at_owner_turn": self.rune_ready_at[uid][name]},
                   caused_by=caused_by)

    def start_turn(self, unit_id):
        if self._fast_state and _cy_state and isinstance(self.units.get(unit_id), _cy_state.FastUnitState):
            return _cy_state.rune_start_turn_fast(self, unit_id)
        unit = self.units.get(unit_id)
        if not (self.active_actor_id is None and unit and unit.alive
                and unit.action_progress.numerator >= unit.action_progress.denominator):
            if unit_id not in self.ready_turns():
                return super().start_turn(unit_id)
        self.rune_turns[unit_id] += 1
        for name, ready_at in list(self.rune_ready_at[unit_id].items()):
            if ready_at == self.rune_turns[unit_id]:
                self._emit("resource.changed", f"rune.{name}", unit_id, unit_id,
                           ["domain.resource", "trigger.turn_start"],
                           amount={"resource": "rune_cooldown", "set": name,
                                   "turns": 0, "ready": True})
        started = super().start_turn(unit_id)
        if not started:
            self._expire_dark_matter_immunity(unit_id)
        return started

    def _expire_dark_matter_immunity(self, unit_id):
        applied = self.dark_matter_immunity.get(unit_id)
        if applied is not None and self.rune_turns[unit_id] >= applied + RUNE_TUNING["dark_matter"]["immunity_turns"]:
            del self.dark_matter_immunity[unit_id]
            self._emit("status.expired", "rune.dark_matter.immunity", unit_id, unit_id,
                       ["domain.status", "trigger.turn_end"],
                       amount={"reason": "duration_elapsed"})

    def end_turn(self):
        if self._fast_state and _cy_state and isinstance(self.units.get(self.active_actor_id), _cy_state.FastUnitState):
            return _cy_state.rune_end_turn_fast(self)
        unit_id = self.active_actor_id
        result = super().end_turn()
        self._expire_dark_matter_immunity(unit_id)
        return result

    def act(self, actor_id, action, target_id=None):
        # Resolve the action first, including its normal resource costs and gains.
        if self._fast_state and _cy_state and isinstance(self.units.get(actor_id), _cy_state.FastUnitState):
            return _cy_state.rune_act_fast(self, actor_id, action, target_id)
        first_event = len(self._event_log)
        result = super().act(actor_id, action, target_id)
        actor = self.units[actor_id]
        if action not in ETERNAL_SUN_ACTIONS or not actor.spec.rune_set_strengths:
            return result
        stacks = self.amplify_pending.get(actor_id, 0)
        amplify = (actor.alive and self._rune_ready(actor, "amplify")
                   and stacks < RUNE_TUNING["amplify"]["max_stacks"])
        eternal_sun = self._rune_ready(actor, "eternal_sun")
        if not amplify and not eternal_sun:
            return result
        cause = next((e["event_id"] for e in self._event_log[first_event:]
                      if e["event_type"] == "action.resolved"
                      and e["actor_id"] == actor_id), None)
        if amplify:
            self.amplify_pending[actor_id] = stacks + 1
            self.apply_basic_amplification(actor_id, self._rune_value(actor, "amplify", "basic_amplification"),
                                           actor_id, mechanic_id="rune.amplify",
                                           caused_by=[cause] if cause else [])
        if eternal_sun:
            causes = [cause] if cause else []
            self._change_energy(actor, self._rune_value(actor, "eternal_sun", "energy"),
                                "rune.eternal_sun", caused_by=causes)
            self._rune_cooldown(actor, "eternal_sun", causes)
        return result

    def _rune_recycle(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_rune_recycle_fast(self, actor)
        if not actor.spec.rune_set_strengths or not self._rune_ready(actor, "recycle"):
            return
        points = self._rune_value(actor, "recycle", "skill_points")
        before = self.skill_points
        self._change_sp(points, "rune.recycle", actor.spec.unit_id)
        if self.skill_points > before:
            self._rune_cooldown(actor, "recycle")

    def _rune_progress(self, actor, target, name, percent, sign):
        if self._fast_state and _cy_state:
            result = _cy_state.rune_progress_fast(self, actor, target, name, percent, sign)
            if result is not NotImplemented:
                return result
        before = target.action_progress
        target.action_progress += sign * Fraction(str(percent)) / 100
        uid = target.spec.unit_id
        event = self._emit("turn.progress_changed", f"rune.{name}", actor.spec.unit_id, uid,
                           ["domain.turn_order",
                            "effect.action_advance" if sign > 0 else "effect.action_delay",
                            "trigger.reaction", f"target.{target.spec.side}"],
                           amount={"action_advance_percent" if sign > 0 else "action_delay_percent": percent},
                           state_change={"field": "action_progress", "before": str(before),
                                         "after": str(target.action_progress)})
        if before < 1 <= target.action_progress:
            self._emit("turn.ready", f"rune.{name}", uid, uid,
                       ["domain.turn_order", "trigger.reaction"], caused_by=[event])
        return event

    def _basic(self, actor, target_id, *, caused_by=None):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_basic_fast(self, actor, target_id, caused_by=caused_by)
        if not actor.spec.rune_set_strengths and not self.amplify_pending.get(actor.spec.unit_id, 0):
            return super()._basic(actor, target_id, caused_by=caused_by)
        stacks = self.amplify_pending.get(actor.spec.unit_id, 0)
        start = len(self._event_log)
        result = super()._basic(actor, target_id, caused_by=caused_by)
        if actor.alive and self._rune_ready(actor, "thorns"):
            from two_tone import round_ratio
            cause = next((e["event_id"] for e in self._event_log[start:]
                          if e["event_type"] == "action.resolved"
                          and e["actor_id"] == actor.spec.unit_id
                          and e["mechanic_id"].endswith(".basic_attack")), None)
            if cause:
                percent = self._rune_value(actor, "thorns", "shield")
                shield = round_ratio(actor.spec.stats.hp * percent, 100)
                self.grant_shield(actor.spec.unit_id, shield, actor.spec.unit_id,
                                  caused_by=[cause], mechanic_id="rune.thorns")
                self._rune_cooldown(actor, "thorns", [cause])
        if stacks and any(e["event_type"] == "health.damage"
                          and e["actor_id"] == actor.spec.unit_id
                          and e["mechanic_id"].endswith(".basic_attack")
                          and e["amount"]["applied"] + e["amount"].get("shield_absorbed", 0) > 0
                          for e in self._event_log[start:]):
            self.amplify_pending.pop(actor.spec.unit_id, None)
            self._rune_cooldown(actor, "amplify")
        elif stacks and actor.alive:
            # Restore the consumed Rune bonus if the Basic dealt no damage.
            self.apply_basic_amplification(actor.spec.unit_id,
                                           stacks * self._rune_value(actor, "amplify", "basic_amplification"),
                                           actor.spec.unit_id, mechanic_id="rune.amplify")
        return result

    def _on_attack_received(self, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
        if self._fast_state and _cy_state and isinstance(attacker, _cy_state.FastUnitState):
            return _cy_state.rune_on_attack_received_fast(self, attacker, defender, damage_event_id, hp_lost, shield_absorbed)
        super()._on_attack_received(attacker, defender, damage_event_id, hp_lost, shield_absorbed)
        strength = self._rune_strength(defender, "thorns")
        if (strength not in (50, 100) or "rune.thorns" in defender.spec.disabled_mechanics
                or shield_absorbed <= 0 or not attacker.alive or attacker is defender):
            return
        from two_tone import round_ratio
        percent = self._rune_value(defender, "thorns", "reflect")
        amount = round_ratio(shield_absorbed * percent, 100)
        if not amount:
            return
        reaction = self._emit(
            "action.resolved", "rune.thorns", defender.spec.unit_id, attacker.spec.unit_id,
            ["trigger.reaction", "effect.reflect", "damage.true"],
            amount={"shield_absorbed": shield_absorbed, "reflect_percent": percent,
                    "strength": strength, "requested": amount},
            caused_by=[damage_event_id])
        lost = self._fixed_hp_damage(attacker, amount, defender.spec.unit_id, "rune.thorns.reflect",
                                     caused_by=[reaction], reaction=True)
        self._siphon(defender, lost, reaction)

    def _enhance(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_enhance_fast(self, actor)
        result = super()._enhance(actor)
        self._rune_recycle(actor)
        return result

    def _radiant_glow(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_radiant_glow_fast(self, actor)
        result = super()._radiant_glow(actor)
        self._rune_recycle(actor)
        return result

    def _tidal_wave(self, actor, target_id):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_tidal_wave_fast(self, actor, target_id)
        result = super()._tidal_wave(actor, target_id)
        self._rune_recycle(actor)
        return result

    def _sponsor(self, actor, target_id):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_sponsor_fast(self, actor, target_id)
        result = super()._sponsor(actor, target_id)
        self._rune_recycle(actor)
        if target_id != actor.spec.unit_id and self._rune_ready(actor, "unity"):
            percent = self._rune_value(actor, "unity", "advance")
            events = [self._rune_progress(actor, self.units[uid], "unity", percent, 1)
                      for uid in self._living_ids(actor.spec.side)]
            self._rune_cooldown(actor, "unity", events)
        return result

    def _first_strike(self, actor, target_id):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_first_strike_fast(self, actor, target_id)
        result = super()._first_strike(actor, target_id)
        self._rune_recycle(actor)
        return result

    def _luna_exposed(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_luna_exposed_fast(self, actor)
        result = super()._luna_exposed(actor)
        self._rune_recycle(actor)
        return result

    def _arcane_acid(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_arcane_acid_fast(self, actor)
        result = super()._arcane_acid(actor)
        self._rune_recycle(actor)
        return result

    def _body_slam(self, actor, target_id):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_body_slam_fast(self, actor, target_id)
        result = super()._body_slam(actor, target_id)
        self._rune_recycle(actor)
        return result

    def _blood_shield(self, actor):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_blood_shield_fast(self, actor)
        result = super()._blood_shield(actor)
        self._rune_recycle(actor)
        if not self._rune_ready(actor, "unity"):
            return result
        other_allies = [uid for uid in self._living_ids(actor.spec.side)
                        if uid != actor.spec.unit_id]
        if other_allies:
            percent = self._rune_value(actor, "unity", "advance")
            events = [self._rune_progress(actor, self.units[uid], "unity", percent, 1)
                      for uid in self._living_ids(actor.spec.side)]
            self._rune_cooldown(actor, "unity", events)
        return result

    def _attack(self, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, **kwargs):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_attack_fast(self, actor, target_ids, damage_type, multiplier_quarters, mechanic_id=mechanic_id, **kwargs)
        active = (mechanic_id in {"dylan.first_strike", "luna.exposed", "tsunade.body_slam", "lily.arcane_acid", "angel.tidal_wave"}
                  and self._rune_ready(actor, "aftermath"))
        if active:
            kwargs["echo_percent"] = self._rune_value(actor, "aftermath", "echo")
            kwargs["echo_source_id"] = actor.spec.unit_id
        result = super()._attack(actor, target_ids, damage_type, multiplier_quarters,
                                 mechanic_id=mechanic_id, **kwargs)
        if active:
            self._rune_cooldown(actor, "aftermath", [result])
        return result

    def _ultimate(self, actor, target_id):
        if self._fast_state and _cy_state and isinstance(actor, _cy_state.FastUnitState):
            return _cy_state.rune_ultimate_fast(self, actor, target_id)
        result = super()._ultimate(actor, target_id)
        if actor.spec.rune_set_strengths and self._rune_ready(actor, "dark_matter"):
            enemies = self._living_ids(self._opposing_side(actor))
            percent = dark_matter_delay(len(enemies), self._rune_strength(actor, "dark_matter"))
            for uid in enemies:
                if uid in self.dark_matter_immunity:
                    continue
                event = self._rune_progress(actor, self.units[uid], "dark_matter", percent, -1)
                self.dark_matter_immunity[uid] = self.rune_turns[uid]
                self._emit("status.applied", "rune.dark_matter.immunity",
                           actor.spec.unit_id, uid, ["domain.status", "effect.dark_matter_immunity"],
                           amount={"turns": RUNE_TUNING["dark_matter"]["immunity_turns"]},
                           duration={"value": RUNE_TUNING["dark_matter"]["immunity_turns"], "unit": "target_turns",
                                     "remaining": RUNE_TUNING["dark_matter"]["immunity_turns"]},
                           caused_by=[event])
        return result

