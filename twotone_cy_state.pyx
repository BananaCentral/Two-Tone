# cython: language_level=3
"""Compact Cython state used by outcome-only battles."""
from fractions import Fraction
cdef object engine = None


def blast_scores_fast(tuple formation, tuple living):
    """Score blast centers in formation order without repeated list scans."""
    cdef set alive = set(living)
    cdef list scores = [], tied = []
    cdef Py_ssize_t index, size = len(formation), count, maximum = -1
    cdef object uid
    for uid in living:
        index = formation.index(uid)
        count = 1
        if index > 0 and formation[index - 1] in alive:
            count += 1
        if index + 1 < size and formation[index + 1] in alive:
            count += 1
        scores.append((uid, count))
        if count > maximum:
            maximum = count
            tied = [uid]
        elif count == maximum:
            tied.append(uid)
    return tuple(scores), tuple(tied)


def rune_ready_fast(battle, actor, name):
    """Check an equipped rune's cooldown through typed unit state."""
    cdef FastUnitState unit
    cdef object uid, strength
    if not isinstance(actor, FastUnitState):
        return NotImplemented
    unit = <FastUnitState>actor
    uid = unit.spec.unit_id
    strength = unit.spec._rune_strengths.get(name, 0)
    return (strength in (50, 100) and f"rune.{name}" not in unit.spec.disabled_mechanics
            and battle.rune_turns[uid] >= battle.rune_ready_at[uid].get(name, 0))


def rune_progress_fast(battle, actor, target, name, percent, sign):
    """Advance or delay a typed unit while retaining exact turn progress."""
    cdef FastUnitState source, unit
    cdef object before, uid, event
    if not isinstance(actor, FastUnitState) or not isinstance(target, FastUnitState):
        return NotImplemented
    source = <FastUnitState>actor
    unit = <FastUnitState>target
    before = unit.action_progress
    unit.action_progress += sign * Fraction(str(percent)) / 100
    uid = unit.spec.unit_id
    event = battle._emit("turn.progress_changed", f"rune.{name}", source.spec.unit_id, uid,
                         ["domain.turn_order",
                          "effect.action_advance" if sign > 0 else "effect.action_delay",
                          "trigger.reaction", f"target.{unit.spec.side}"],
                         amount={"action_advance_percent" if sign > 0 else "action_delay_percent": percent},
                         state_change={"field": "action_progress", "before": str(before),
                                       "after": str(unit.action_progress)})
    if before < 1 <= unit.action_progress:
        battle._emit("turn.ready", f"rune.{name}", uid, uid,
                     ["domain.turn_order", "trigger.reaction"], caused_by=[event])
    return event


cdef class FastUnitState:
    cdef public object spec
    cdef public object current_hp
    cdef public object energy
    cdef public object action_progress
    cdef public bint downed
    cdef public bint removed
    cdef public object stunned_turns
    cdef public Py_ssize_t enhance_stacks
    cdef public Py_ssize_t follow_up_charges
    cdef public object next_basic_amplification_percent
    cdef public object basic_amplification_sources
    cdef public object next_magical_amplification_sources
    cdef public object ricochet_owner_id
    cdef public object stun_instance_id
    cdef public object marks
    cdef public object mark_instance_ids
    cdef public object exposed_stacks
    cdef public object vulnerability_effects
    cdef public object shred_effects
    cdef public Py_ssize_t meteor_shower_charges
    cdef public object meteor_shower_instance_id
    cdef public object shields
    cdef public object taunts
    cdef public object reflect_effects
    cdef public object timed_attack_boosts
    cdef public object timed_critical_boosts
    cdef public object blood_pact_boosts
    cdef public object desolated_prison_turns
    cdef public object desolated_prison_applied_turn
    cdef public object desolated_prison_trigger_turn
    cdef public object desolated_prison_sources
    cdef public object magical_amplification_turns
    cdef public object magical_amplification_applied_turn
    cdef public object magical_amplification_instance
    cdef public object attack_boost_percent
    cdef public object speed_boost_percent
    cdef public object slows
    cdef public Py_ssize_t tidal_wave_mode
    cdef public object empowered_hydration_turns
    cdef public object fortified_percent
    cdef public object bleed_stacks
    cdef public Py_ssize_t cosmic_veil_stacks
    cdef public object radiant_glow
    cdef public object prismatic_field_turns
    cdef public object prismatic_field_applied_turn
    cdef public object field_attack_bonuses

    def __init__(self, spec, current_hp, energy, *, follow_up_charges=0,
                 cosmic_veil_stacks=0, speed_boost_percent=0, fortified_percent=0):
        global engine
        if engine is None:
            import two_tone
            engine = two_tone
        self.spec = spec
        self.current_hp = current_hp
        self.energy = energy
        self.action_progress = Fraction(0)
        self.downed = False
        self.removed = False
        self.stunned_turns = 0
        self.enhance_stacks = 0
        self.follow_up_charges = follow_up_charges
        self.next_basic_amplification_percent = 0
        self.basic_amplification_sources = []
        self.next_magical_amplification_sources = []
        self.ricochet_owner_id = None
        self.stun_instance_id = None
        self.marks = {}
        self.mark_instance_ids = {}
        self.exposed_stacks = []
        self.vulnerability_effects = []
        self.shred_effects = []
        self.meteor_shower_charges = 0
        self.meteor_shower_instance_id = None
        self.shields = []
        self.taunts = []
        self.reflect_effects = []
        self.timed_attack_boosts = []
        self.timed_critical_boosts = []
        self.blood_pact_boosts = {}
        self.desolated_prison_turns = 0
        self.desolated_prison_applied_turn = -1
        self.desolated_prison_trigger_turn = -1
        self.desolated_prison_sources = set()
        self.magical_amplification_turns = 0
        self.magical_amplification_applied_turn = -1
        self.magical_amplification_instance = None
        self.attack_boost_percent = 0
        self.speed_boost_percent = speed_boost_percent
        self.slows = []
        self.tidal_wave_mode = 0
        self.empowered_hydration_turns = 0
        self.fortified_percent = fortified_percent
        self.bleed_stacks = []
        self.cosmic_veil_stacks = cosmic_veil_stacks
        self.radiant_glow = {}
        self.prismatic_field_turns = 0
        self.prismatic_field_applied_turn = -1
        self.field_attack_bonuses = {}

    @property
    def effective_critical_chance(self) -> int | float:
        if not self.timed_critical_boosts:
            return self.spec.stats.critical_chance
        bonus = engine.CHARACTER_TUNING["dylan"]["critical_boost"] * len(self.timed_critical_boosts)
        return engine._scaled_percent(self.spec.stats.critical_chance, 100 + bonus)

    @property
    def effective_attack(self) -> int:
        if not self.attack_boost_percent and not self.timed_attack_boosts and not self.field_attack_bonuses:
            return self.spec.stats.attack
        boost = (self.attack_boost_percent + sum(b.percent for b in self.timed_attack_boosts)
                 + sum(self.field_attack_bonuses.values()))
        return engine.round_ratio(self.spec.stats.attack * (100 + boost), 100)

    @property
    def effective_speed(self) -> int:
        if not self.slows and not self.speed_boost_percent:
            return max(1, self.spec.stats.speed)
        slow = sum(effect["percent"] for effect in self.slows)
        return max(1, engine.round_ratio(self.spec.stats.speed * (100 + self.speed_boost_percent - slow), 100))

    @property
    def effective_defenses(self) -> tuple[int, int]:
        if not self.shred_effects:
            return self.spec.stats.physical_defense, self.spec.stats.magical_defense
        physical = sum(e.percent for e in self.shred_effects if e.kind in ("both", "physical"))
        magical = sum(e.percent for e in self.shred_effects if e.kind in ("both", "magical"))
        return (engine.shredded_defense(self.spec.stats.physical_defense, physical),
                engine.shredded_defense(self.spec.stats.magical_defense, magical))

    @property
    def damage_attack(self) -> int:
        """Attack value for damage calculations, including Armored Assault."""
        strength = self.spec.armored_assault_strength
        attack = self.effective_attack
        if strength not in (50, 100) or "rune.armored_assault" in self.spec.disabled_mechanics:
            return attack
        tuning = engine.RUNE_TUNING["armored_assault"]
        physical, magical = self.effective_defenses
        budget = tuning["budget_per_damage_point"]
        multiplier = tuning["defense_multiplier_halves" if strength == 100
                            else "two_piece_defense_multiplier_halves"]
        return engine.round_ratio((physical + magical) * multiplier * budget
                           + 2 * attack * tuning["attack_budget_per_point"], 2 * budget)

    @property
    def vulnerability_percent(self) -> int:
        if not self.vulnerability_effects:
            return 0
        return sum(effect.percent for effect in self.vulnerability_effects)

    @property
    def alive(self) -> bool:
        return not self.downed and not self.removed


def living_ids_fast(dict units, list formation):
    """Collect living IDs with direct Cython state access."""
    cdef object uid, value
    cdef FastUnitState unit
    cdef list living = []
    for uid in formation:
        value = units[uid]
        if not isinstance(value, FastUnitState):
            return NotImplemented
        unit = <FastUnitState>value
        if not unit.downed and not unit.removed:
            living.append(uid)
    return living


def outcome_fast(dict units, dict formation):
    """Check victory in formation order using typed state fields."""
    cdef object uid, value, side
    cdef FastUnitState unit
    for side in ("enemy", "ally"):
        for uid in formation[side]:
            value = units[uid]
            if not isinstance(value, FastUnitState):
                return NotImplemented
            unit = <FastUnitState>value
            if not unit.downed and not unit.removed:
                break
        else:
            return "ally_victory" if side == "enemy" else "enemy_victory"
    return None


cdef inline long long _round_positive_ratio(long long n, long long d) noexcept:
    cdef long long q = n // d
    cdef long long r = n % d
    return q + (r >= d - r)


cdef object _defense_damage(FastUnitState actor, FastUnitState target,
                            object amount, object damage_type):
    """Calculate ordinary defense with bounded integers and exact rounding."""
    cdef object attack_obj = actor.damage_attack
    cdef object physical, magical, physical_pen, magical_pen, ignore_obj
    cdef long long attack, defense_twice, ignore, numerator, denominator, raw
    if damage_type == "true" or attack_obj == 0:
        return amount
    if (type(attack_obj) is not int or not 0 < attack_obj <= 1000000
            or type(amount) is not int or not 0 <= amount <= 1000000):
        return NotImplemented
    physical, magical = target.effective_defenses
    physical_pen, magical_pen = actor.spec.penetration()
    if physical_pen or magical_pen:
        physical, magical = engine.penetrated_defenses(
            target.spec.stats.physical_defense, target.spec.stats.magical_defense,
            physical, magical, physical_pen, magical_pen)
    ignore_obj = actor.spec.defense_ignore_percent
    if (type(physical) is not int or type(magical) is not int
            or type(ignore_obj) is not int or abs(physical) > 1000000
            or abs(magical) > 1000000 or abs(ignore_obj) > 10000):
        return NotImplemented
    if damage_type == "physical":
        defense_twice = 2 * physical
    elif damage_type == "magical":
        defense_twice = 2 * magical
    elif damage_type == "mixed" or damage_type == "mixed_true":
        defense_twice = physical + magical
    else:
        return NotImplemented
    attack = attack_obj
    ignore = ignore_obj
    raw = amount
    denominator = attack * 200
    numerator = denominator - defense_twice * (100 - ignore)
    if numerator < 0:
        numerator = 0
    if damage_type == "mixed_true":
        numerator += denominator
        denominator *= 2
    return _round_positive_ratio(raw * numerator, denominator)


cdef object _absorb_shields_fast(object battle, FastUnitState target,
                                 object damage, object caused_by):
    """Consume shield pools in source order, preserving event IDs."""
    cdef object shield, absorbed, before, remaining = damage
    cdef list shields = target.shields
    if not shields:
        return remaining
    for shield in shields[:]:
        if remaining <= 0:
            break
        absorbed = min(shield.amount, remaining)
        before = shield.amount
        shield.amount -= absorbed
        remaining -= absorbed
        battle._emit("shield.absorbed", "status.shield", shield.source_id,
                     target.spec.unit_id, ["domain.health", "effect.shield"],
                     amount={"absorbed": absorbed, "unit": "HP"},
                     state_change={"field": "shield_pool", "before": before,
                                   "after": shield.amount},
                     caused_by=[caused_by, shield.instance_id],
                     effect_instance_id=shield.instance_id)
        if shield.amount == 0:
            shields.remove(shield)
    return remaining


def tick_statuses_fast(battle, target):
    """Tick marks, shred, and vulnerability in reference event order."""
    cdef FastUnitState unit
    cdef object mark_id, remaining, after, instance_id
    if not isinstance(target, FastUnitState):
        return False
    unit = <FastUnitState>target
    for mark_id, remaining in list(unit.marks.items()):
        after = remaining - 1
        instance_id = unit.mark_instance_ids.get(mark_id)
        unit.marks[mark_id] = after
        battle._emit("status.ticked", f"status.{mark_id}", unit.spec.unit_id,
                     unit.spec.unit_id, ["domain.status", "effect.mark", "trigger.turn_start"],
                     amount={"remaining": after, "unit": "target_turns"},
                     state_change={"field": f"marks.{mark_id}", "before": remaining, "after": after},
                     duration={"value": remaining, "unit": "target_turns",
                               "tick_at": "turn_start", "remaining": after},
                     effect_instance_id=instance_id)
        if after <= 0:
            del unit.marks[mark_id]
            unit.mark_instance_ids.pop(mark_id, None)
            if mark_id == "ricochet":
                unit.ricochet_owner_id = None
            battle._emit("status.expired", f"status.{mark_id}", unit.spec.unit_id,
                         unit.spec.unit_id, ["domain.status", "effect.mark"],
                         amount={"reason": "duration_elapsed"},
                         duration={"value": remaining, "unit": "target_turns",
                                   "tick_at": "turn_start", "remaining": 0},
                         effect_instance_id=instance_id)
    for stack in list(unit.exposed_stacks):
        before = stack.remaining_turns
        stack.remaining_turns -= 1
        battle._emit("status.ticked", "luna.exposed", unit.spec.unit_id,
                   unit.spec.unit_id,
                   ["domain.status", "effect.mark", "trigger.turn_start"],
                   amount={"mark": "exposed", "remaining": stack.remaining_turns,
                           "unit": "target_turns"},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": stack.remaining_turns},
                   effect_instance_id=stack.mark_instance_id)
        if stack.remaining_turns <= 0:
            unit.exposed_stacks.remove(stack)
            battle._emit("status.expired", "luna.exposed", unit.spec.unit_id,
                       unit.spec.unit_id, ["domain.status", "effect.mark"],
                       amount={"mark": "exposed", "reason": "duration_elapsed"},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=stack.mark_instance_id)
    for effect in list(unit.shred_effects):
        before = effect.remaining_turns
        effect.remaining_turns -= 1
        tags = ["domain.status", "effect.debuff", "effect.shred"]
        if effect.kind in {"both", "physical"}:
            tags.append("effect.physical_shred")
        if effect.kind in {"both", "magical"}:
            tags.append("effect.magical_shred")
        battle._emit("status.ticked", "status.shred", unit.spec.unit_id,
                   unit.spec.unit_id, [*tags, "trigger.turn_start"],
                   amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                           "remaining": effect.remaining_turns},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            defenses_before = unit.effective_defenses
            unit.shred_effects.remove(effect)
            battle._emit("status.expired", "status.shred", unit.spec.unit_id,
                       unit.spec.unit_id, tags,
                       amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                               "reason": "duration_elapsed"},
                       state_change={"field": "defenses", "before": list(defenses_before),
                                     "after": list(unit.effective_defenses)},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=effect.instance_id)
    for effect in list(unit.vulnerability_effects):
        before_vulnerability = unit.vulnerability_percent
        before = effect.remaining_turns
        effect.remaining_turns -= 1
        battle._emit("status.ticked", "status.vulnerability", unit.spec.unit_id,
                   unit.spec.unit_id,
                   ["domain.status", "effect.debuff", "trigger.turn_start"],
                   amount={"vulnerability_percent": effect.percent,
                           "remaining": effect.remaining_turns,
                           "unit": "target_turns"},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            unit.vulnerability_effects.remove(effect)
            battle._emit("status.expired", "status.vulnerability", unit.spec.unit_id,
                       unit.spec.unit_id, ["domain.status", "effect.debuff"],
                       amount={"vulnerability_percent": effect.percent,
                               "reason": "duration_elapsed"},
                       state_change={"field": "vulnerability_percent",
                                     "before": before_vulnerability,
                                     "after": unit.vulnerability_percent},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=effect.instance_id)
    return True


def resolve_lethality_fast(battle, actor, target, was_marked, caused_by, critical):
    """Resolve Dylan's mark and execution using typed unit state."""
    cdef FastUnitState source, victim
    cdef object threshold, before, instance_id
    if not isinstance(actor, FastUnitState) or not isinstance(target, FastUnitState):
        return False
    source = <FastUnitState>actor
    victim = <FastUnitState>target
    if not victim.alive:
        return True
    if was_marked:
        threshold = engine.CHARACTER_TUNING["dylan"][
            "critical_execute_threshold" if critical else "execute_threshold"]
        if victim.current_hp * 100 <= victim.spec.stats.hp * threshold:
            before = victim.current_hp
            victim.current_hp = 0
            victim.removed = True
            battle._emit("unit.removed", "dylan.lethality", source.spec.unit_id,
                         victim.spec.unit_id,
                         ["domain.health", "effect.mark", "effect.execute",
                          "effect.knockout", "metric.units_knocked_out"],
                         amount={"threshold_percent": threshold, "reason": "execute",
                                 "critical": critical},
                         state_change={"field": "current_hp", "before": before, "after": 0},
                         caused_by=[caused_by])
            battle._remove_source_taunts(victim)
        return True
    instance_id = battle._emit(
        "status.applied", "dylan.lethality", source.spec.unit_id, victim.spec.unit_id,
        ["domain.status", "effect.mark", "target.enemy"],
        amount={"mark": "lethality", "duration": 2, "unit": "target_turns"},
        state_change={"field": "marks.lethality", "before": 0, "after": 2},
        duration={"value": 2, "unit": "target_turns", "tick_at": "turn_start", "remaining": 2})
    victim.marks["lethality"] = 2
    victim.mark_instance_ids["lethality"] = instance_id
    return True


def resolve_hit_fast(battle, attacker, defender, amount, damage_type, action_id):
    """Resolve an outcome-only hit using typed state fields.

    Shield absorption and critical rolls retain the battle's existing handlers
    so their effects and random-number order match the reference engine.
    """
    cdef FastUnitState actor, target
    cdef object after_defense, defense_factor, vulnerability, fortified
    cdef object adjusted, after_vulnerability, before_critical, final_damage
    cdef object remaining_damage, applied, knockout = None
    cdef bint critical
    if not isinstance(attacker, FastUnitState) or not isinstance(defender, FastUnitState):
        return NotImplemented
    actor = <FastUnitState>attacker
    target = <FastUnitState>defender
    after_defense = _defense_damage(actor, target, amount, damage_type)
    if after_defense is NotImplemented:
        after_defense, defense_factor = battle._apply_defense(actor, target, amount, damage_type)
    vulnerability = target.vulnerability_percent
    fortified = min(50, target.fortified_percent)
    adjusted = (engine._native_adjust_damage(after_defense, vulnerability, fortified)
                if engine._native_adjust_damage else NotImplemented)
    if adjusted is NotImplemented:
        after_vulnerability = engine.round_ratio(after_defense * (100 + vulnerability), 100)
        before_critical = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
    else:
        after_vulnerability, before_critical = adjusted
    final_damage, critical = battle._critical_damage(actor.spec.unit_id, before_critical)
    remaining_damage = _absorb_shields_fast(battle, target, final_damage, action_id)
    applied = min(target.current_hp, remaining_damage)
    target.current_hp = target.current_hp - applied
    if target.current_hp == 0:
        if target.spec.side == "ally":
            target.downed = True
            knockout = "unit.knocked_out"
        else:
            target.removed = True
            knockout = "unit.removed"
    return final_damage, critical, remaining_damage, applied, knockout


def tick_reflect_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    for effect in list(target.reflect_effects):
        if effect.applied_turn == battle.turn_counter:
            continue
        effect.remaining_turns -= 1
        battle._emit("status.ticked", "status.reflect", effect.source_id,
                   target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                   amount={"remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            target.reflect_effects.remove(effect)
            battle._emit("status.expired", "status.reflect", effect.source_id,
                       target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                       amount={"reason": "duration_elapsed"},
                       effect_instance_id=effect.instance_id)
    return True


def tick_taunts_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    for taunt in list(target.taunts):
        taunt.remaining_turns -= 1
        if taunt.remaining_turns <= 0 or battle.units[taunt.source_id].removed:
            target.taunts.remove(taunt)
            battle._emit("status.expired", "status.taunt", taunt.source_id,
                       target.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                       amount={"reason": "duration_elapsed" if taunt.remaining_turns <= 0
                               else "source_unavailable"},
                       effect_instance_id=taunt.instance_id)
    return True


def tick_blood_pact_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for source, boost in list(unit.blood_pact_boosts.items()):
        if boost["applied_turn"] == battle.turn_counter:
            continue
        boost["remaining_turns"] -= 1
        if not boost["remaining_turns"]:
            del unit.blood_pact_boosts[source]
            battle._emit("status.expired", "logan.blood_pact.empowered", source,
                       unit.spec.unit_id, ["domain.status", "effect.buff", "effect.siphon"],
                       amount={"reason": "duration_elapsed", "percent": engine.CHARACTER_TUNING["logan"]["siphon"]},
                       effect_instance_id=boost["instance_id"])
    return True


def tick_bleed_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    if not target.bleed_stacks:
        return True
    before = len(target.bleed_stacks)
    stack = target.bleed_stacks.pop(0)
    tick = battle._emit("status.ticked", "status.bleed", target.spec.unit_id, target.spec.unit_id,
                      ["domain.status", "effect.dot", "trigger.turn_start"],
                      amount={"remaining": before - 1, "percent": 2},
                      state_change={"field": "bleed_stacks", "before": before, "after": before - 1},
                      caused_by=[stack["instance_id"]])
    amount = engine.round_ratio(target.spec.stats.hp * 2, 100)
    lost = battle._fixed_hp_damage(target, amount, stack["source_id"], "status.bleed", caused_by=[tick])
    source = battle.units.get(stack["source_id"])
    if source is not None:
        battle._siphon(source, lost, tick)
    return True


def end_slow_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for effect in list(unit.slows):
        effect["remaining_turns"] -= 1
        battle._emit("status.ticked", effect["mechanic_id"], effect["source_id"],
                   unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                   amount={"remaining": effect["remaining_turns"], "unit": "target_turns"})
        if effect["remaining_turns"] == 0:
            unit.slows.remove(effect)
            battle._emit("status.expired", effect["mechanic_id"], effect["source_id"],
                       unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                       amount={"reason": "duration_elapsed"})
    return True


def tick_timed_attack_boosts_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for boost in list(unit.timed_attack_boosts):
        if boost.applied_turn == battle.turn_counter:
            continue
        boost.remaining_turns -= 1
        if boost.remaining_turns == 0:
            before = unit.effective_attack
            unit.timed_attack_boosts.remove(boost)
            battle._emit("status.expired", "tsunade.thrash.attack_boost", boost.source_id,
                       unit.spec.unit_id, ["domain.status", "effect.attack_boost"],
                       amount={"reason": "duration_elapsed"},
                       state_change={"field": "effective_attack", "before": before,
                                     "after": unit.effective_attack},
                       duration={"value": 2, "unit": "target_turns", "remaining": 0},
                       effect_instance_id=boost.instance_id)
    return True


def tick_critical_boosts_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for boost in list(unit.timed_critical_boosts):
        if boost.applied_turn == battle.turn_counter:
            continue
        boost.remaining_turns -= 1
        if not boost.remaining_turns:
            unit.timed_critical_boosts.remove(boost)
            battle._emit("status.expired", "dylan.basic_attack.critical_boost",
                       unit.spec.unit_id, unit.spec.unit_id,
                       ["domain.status", "effect.buff", "stat.critical_chance"],
                       amount={"reason": "duration_elapsed"}, effect_instance_id=boost.instance_id)
    return True


def tick_lily_amplification_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    if (not unit.magical_amplification_turns
            or unit.magical_amplification_applied_turn == battle.turn_counter):
        return True
    unit.magical_amplification_turns -= 1
    if not unit.magical_amplification_turns:
        battle._emit("status.expired", "lily.primordial_energy.amplification",
                   unit.spec.unit_id, unit.spec.unit_id,
                   ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "duration_elapsed"},
                   effect_instance_id=unit.magical_amplification_instance)
        unit.magical_amplification_instance = None
    return True


def tick_radiant_glow_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    tuning = engine.CHARACTER_TUNING["aurora"]
    for source_id, glow in list(target.radiant_glow.items()):
        if not target.alive:
            break
        tick = battle._emit("status.ticked", "aurora.radiant_glow", source_id, target.spec.unit_id,
                          ["domain.status", "effect.dot", "trigger.turn_start"],
                          amount={"stacks": glow["stacks"], "percent_per_stack": tuning["glow_percent"]},
                          caused_by=[glow["instance_id"]])
        amount = engine.round_ratio(target.spec.stats.hp * tuning["glow_percent"] * glow["stacks"], 100)
        lost = battle._fixed_hp_damage(target, amount, source_id, "aurora.radiant_glow", caused_by=[tick])
        source = battle.units.get(source_id)
        if source is not None:
            battle._siphon(source, lost, tick)
        if not target.alive:
            break
        glow["remaining_turns"] -= 1
        if glow["remaining_turns"] == 0:
            del target.radiant_glow[source_id]
            battle._emit("status.expired", "aurora.radiant_glow", source_id, target.spec.unit_id,
                       ["domain.status", "effect.dot"], amount={"reason": "duration_elapsed"},
                       caused_by=[tick], effect_instance_id=glow["instance_id"])
    return True


def tick_prismatic_field_fast(battle, value):
    cdef FastUnitState actor
    if not isinstance(value, FastUnitState):
        return False
    actor = <FastUnitState>value
    if not actor.prismatic_field_turns or actor.prismatic_field_applied_turn == battle.turn_counter:
        return True
    actor.prismatic_field_turns -= 1
    if actor.prismatic_field_turns:
        return True
    uid = actor.spec.unit_id
    for ally_id in battle.formation[actor.spec.side]:
        battle.units[ally_id].field_attack_bonuses.pop(uid, None)
    battle._emit("status.expired", "aurora.prismatic_field", uid, uid,
               ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"reason": "duration_elapsed"})
    return True


def end_blood_effects_fast(battle, value):
    """Advance active turn-end effects in the same order as the reference."""
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    if unit.desolated_prison_turns and unit.desolated_prison_applied_turn != battle.turn_counter:
        unit.desolated_prison_turns -= 1
        if not unit.desolated_prison_turns:
            battle._emit("status.expired", "shade.desolated_prison", unit.spec.unit_id, unit.spec.unit_id,
                         ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
    if unit.blood_pact_boosts:
        tick_blood_pact_fast(battle, unit)
    if unit.prismatic_field_turns:
        tick_prismatic_field_fast(battle, unit)
    if unit.magical_amplification_turns:
        tick_lily_amplification_fast(battle, unit)
    if unit.timed_attack_boosts:
        tick_timed_attack_boosts_fast(battle, unit)
    if unit.timed_critical_boosts:
        tick_critical_boosts_fast(battle, unit)
    if unit.taunts:
        tick_taunts_fast(battle, unit)
    if unit.reflect_effects:
        tick_reflect_fast(battle, unit)
    return True


def basic_fast(battle, actor, target_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.character == "shade":
        battle._shade_basic(typed_unit, caused_by=caused_by)
    elif typed_unit.spec.character == "soul":
        n = typed_unit.enhance_stacks
        targets = battle._soul_basic_targets(target_id)
        quarters = engine.CHARACTER_TUNING["soul"]["basic_quarters"] * (1 + n)
        battle._attack(typed_unit, targets, "true", quarters,
                     mechanic_id="soul.basic_attack", distribution="full",
                     target_shape="single" if n < 3 else "blast" if n < 5 else "aoe")
        battle._consume_basic_buff(typed_unit)
        if n:
            battle._emit("resource.changed", "soul.basic_attack", typed_unit.spec.unit_id,
                       typed_unit.spec.unit_id, ["domain.resource", "effect.buff"],
                       amount={"resource": "enhance_stacks", "spent": n},
                       state_change={"field": "enhance_stacks", "before": n, "after": 0})
        typed_unit.enhance_stacks = 0
        typed_unit.next_basic_amplification_percent = 0
        battle._change_energy(typed_unit, 10, "soul.basic_attack")
        battle._change_sp(1, "soul.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "aurora":
        battle._attack(typed_unit, battle._living_ids("enemy"), "true", engine.CHARACTER_TUNING["aurora"]["basic_quarters"],
                     mechanic_id="aurora.basic_attack", distribution="full", target_shape="aoe")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, 10, "aurora.basic_attack")
        battle._change_sp(1, "aurora.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "angel":
        targets = battle._selected_targets(typed_unit, "enemy", target_id)
        action = battle._attack(typed_unit, targets, "magical", engine.CHARACTER_TUNING["angel"]["basic_quarters"],
                              mechanic_id="angel.basic_attack", distribution="full", target_shape="single")
        battle._consume_basic_buff(typed_unit)
        if battle.units[targets[0]].alive:
            battle.apply_slow(targets[0], engine.CHARACTER_TUNING["angel"]["slow"],
                            engine.CHARACTER_TUNING["angel"]["slow_turns"], typed_unit.spec.unit_id,
                            "angel.basic_attack.slow", caused_by=[action])
        battle._change_energy(typed_unit, 10, "angel.basic_attack")
        battle._change_sp(1, "angel.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "dawn":
        target_ids = battle._selected_targets(typed_unit, "enemy", target_id)
        multiplier = engine.CHARACTER_TUNING["dawn"]["basic_quarters"]
        battle._attack(typed_unit, target_ids, "magical", multiplier,
                     mechanic_id="dawn.basic_attack", distribution="full",
                     target_shape="single")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, engine.CHARACTER_TUNING["dawn"]["basic_energy"], "dawn.basic_attack")
        battle._change_sp(1, "dawn.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "dylan":
        targets = battle._blast_targets(target_id)
        multiplier = engine.CHARACTER_TUNING["dylan"]["basic_quarters"]
        battle._attack(typed_unit, targets, "physical", multiplier,
                     mechanic_id="dylan.basic_attack", distribution="full",
                     target_shape="blast")
        battle._consume_basic_buff(typed_unit)
        battle._dylan_critical_boost(typed_unit)
        battle._change_energy(typed_unit, 10, "dylan.basic_attack")
        battle._change_sp(1, "dylan.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "lily":
        battle._attack(typed_unit, battle._living_ids("enemy"), "magical", engine.CHARACTER_TUNING["lily"]["basic_quarters"],
                     mechanic_id="lily.basic_attack", distribution="full", target_shape="aoe")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, 10, "lily.basic_attack")
        battle._change_sp(1, "lily.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "tsunade":
        targets = battle._selected_targets(typed_unit, "enemy", target_id)
        battle._attack(typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["basic_quarters"], mechanic_id="tsunade.basic_attack",
                     distribution="full", target_shape="single")
        battle._consume_basic_buff(typed_unit)
        target = battle.units[targets[0]]
        if target.alive and not target.stunned_turns:
            success, event = battle._tsunade_roll(typed_unit, "tsunade.basic_attack.stun", engine.CHARACTER_TUNING["tsunade"]["stun_chance"], targets[0])
            if success:
                battle.apply_stun(targets[0], 1, typed_unit.spec.unit_id, caused_by=[event])
        battle._change_energy(typed_unit, 10, "tsunade.basic_attack")
        battle._change_sp(1, "tsunade.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "logan":
        targets = battle._blast_targets(target_id)
        battle._attack(typed_unit, targets, "magical", engine.CHARACTER_TUNING["logan"]["basic_quarters"],
                     mechanic_id="logan.basic_attack", distribution="full",
                     target_shape="blast")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, 10, "logan.basic_attack")
        battle._change_sp(1, "logan.basic_attack", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "luna":
        targets = battle._living_ids("enemy")
        multiplier = engine.CHARACTER_TUNING["luna"]["basic_quarters"]
        battle._attack(typed_unit, targets, "mixed", multiplier,
                     mechanic_id="luna.basic_attack", distribution="distributed",
                     target_shape="aoe")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, 10, "luna.basic_attack")
        battle._change_sp(1, "luna.basic_attack", typed_unit.spec.unit_id)
    else:
        target_ids = battle._selected_targets(typed_unit, battle._opposing_side(typed_unit), target_id)
        multiplier = typed_unit.spec.basic_multiplier_quarters
        battle._attack(typed_unit, target_ids, typed_unit.spec.basic_damage_type,
                     multiplier,
                     mechanic_id=f"{typed_unit.spec.character}.basic_attack",
                     distribution="full", target_shape="single")
        battle._consume_basic_buff(typed_unit)
        battle._change_energy(typed_unit, 10, f"{typed_unit.spec.character}.basic_attack")
        if typed_unit.spec.side == "ally":
            battle._change_sp(1, f"{typed_unit.spec.character}.basic_attack", typed_unit.spec.unit_id)


def arcane_acid_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = battle._living_ids("enemy")
    if not targets:
        raise ValueError("Arcane Acid requires a living enemy")
    battle._change_sp(-1, "lily.arcane_acid", typed_unit.spec.unit_id)
    action = battle._attack(typed_unit, targets, "magical", engine.CHARACTER_TUNING["lily"]["skill_quarters"], mechanic_id="lily.arcane_acid",
                          distribution="full", target_shape="aoe")
    for uid in targets:
        if battle.units[uid].alive:
            battle.apply_shred(uid, engine.CHARACTER_TUNING["lily"]["shred"], 2, typed_unit.spec.unit_id, kind="magical",
                             mechanic_id="lily.arcane_acid.shred", caused_by=[action])
    battle._change_energy(typed_unit, 20, "lily.arcane_acid")


def body_slam_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = battle._blast_targets(target_id)
    battle._change_sp(-1, "tsunade.body_slam", typed_unit.spec.unit_id)
    attack = battle._attack(typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["skill_quarters"], mechanic_id="tsunade.body_slam",
                          distribution="full", target_shape="blast")
    success, event = battle._tsunade_roll(typed_unit, "tsunade.body_slam.shred", engine.CHARACTER_TUNING["tsunade"]["shred_chance"])
    if success:
        for uid in targets:
            target = battle.units[uid]
            stacks = [e for e in target.shred_effects if e.source_id == typed_unit.spec.unit_id
                      and e.stack_group == "tsunade.body_slam.shred"]
            if target.alive and len(stacks) >= 2:
                for stack in stacks:
                    before = stack.remaining_turns
                    stack.remaining_turns = 2
                    battle._emit("status.refreshed", "tsunade.body_slam.shred", typed_unit.spec.unit_id, uid,
                               ["domain.status", "effect.debuff", "effect.shred", "effect.physical_shred"],
                               amount={"shred_kind": "physical", "shred_percent": engine.CHARACTER_TUNING["tsunade"]["shred"], "maximum_stacks": 2},
                               state_change={"field": "shred_duration", "before": before, "after": 2},
                               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_start", "remaining": 2},
                               caused_by=[attack, event], effect_instance_id=stack.instance_id)
            elif target.alive:
                battle.apply_shred(uid, engine.CHARACTER_TUNING["tsunade"]["shred"], 2, typed_unit.spec.unit_id, kind="physical",
                                 mechanic_id="tsunade.body_slam.shred", caused_by=[attack, event],
                                 stack_group="tsunade.body_slam.shred")
    battle._change_energy(typed_unit, 20, "tsunade.body_slam")


def shade_basic_fast(battle, actor, caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = battle._living_ids("enemy")
    if not targets:
        return
    tuning = engine.CHARACTER_TUNING["shade"]
    action = battle._attack(typed_unit, targets, "mixed", tuning["basic_quarters"],
                          mechanic_id="shade.basic_attack", distribution="full",
                          target_shape="aoe", caused_by=caused_by)
    chance = battle._proc_chance(typed_unit, tuning["delay_chance"])
    roll, success = engine.roll_percent(battle.mechanic_rng, chance)
    event = battle._emit("chance.rolled", "shade.shadow_cast.delay", typed_unit.spec.unit_id, None,
                       ["domain.random"], amount={"chance_percent": chance, "roll": roll,
                       "success": success}, caused_by=[action])
    if success:
        for uid in targets:
            target = battle.units[uid]
            if not target.alive:
                continue
            before = target.action_progress
            target.action_progress -= Fraction(tuning["delay"], 100)
            battle._emit("turn.progress_changed", "shade.basic_attack.delay", typed_unit.spec.unit_id, uid,
                       ["domain.turn_order", "effect.action_delay"],
                       amount={"action_delay_percent": tuning["delay"]},
                       state_change={"field": "action_progress", "before": str(before),
                                     "after": str(target.action_progress)}, caused_by=[event])
    battle._consume_basic_buff(typed_unit)
    battle._change_energy(typed_unit, 10, "shade.basic_attack")
    battle._change_sp(1, "shade.basic_attack", typed_unit.spec.unit_id)


def shade_eclipse_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    cost = 0 if typed_unit.desolated_prison_turns else 1
    if battle.skill_points < cost:
        raise ValueError("Eclipse requires one Skill Point outside Desolated Prison")
    tuning = engine.CHARACTER_TUNING["shade"]
    action = battle._emit("action.resolved", "shade.eclipse", typed_unit.spec.unit_id, None,
                        ["trigger.action", "effect.heal"], amount={"outcome": "applied"})
    if cost:
        battle._change_sp(-cost, "shade.eclipse", typed_unit.spec.unit_id)
    healing = engine.round_ratio(typed_unit.spec.stats.hp * tuning["heal"], 100)
    for uid in battle._living_ids("ally"):
        battle.heal_flat(uid, healing, typed_unit.spec.unit_id, "shade.eclipse", caused_by=[action])
        battle._change_energy(battle.units[uid], tuning["party_energy"], "shade.eclipse",
                            typed_unit.spec.unit_id, caused_by=[action])
    battle._change_energy(typed_unit, tuning["skill_energy"], "shade.eclipse", caused_by=[action])


def trigger_shade_desolated_prison_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.side != "ally" or typed_unit.spec.character == "shade":
        return
    for uid in battle.formation["ally"]:
        shade = battle.units[uid]
        if (shade.spec.character != "shade" or not shade.alive or shade.stunned_turns
                or not shade.desolated_prison_turns or uid == typed_unit.spec.unit_id):
            continue
        if shade.desolated_prison_trigger_turn != battle.turn_counter:
            shade.desolated_prison_trigger_turn = battle.turn_counter
            shade.desolated_prison_sources.clear()
        if typed_unit.spec.unit_id in shade.desolated_prison_sources:
            continue
        shade.desolated_prison_sources.add(typed_unit.spec.unit_id)
        battle._basic(shade, None, caused_by=[cause])


def first_strike_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    if target_id not in battle._living_ids("enemy"):
        raise ValueError("First Strike requires a living enemy target")
    target = battle.units[target_id]
    multiplier_quarters = engine.CHARACTER_TUNING["dylan"]["first_strike_marked_quarters" if target.marks.get("lethality", 0) else "first_strike_unmarked_quarters"]
    battle._change_sp(-1, "dylan.first_strike", typed_unit.spec.unit_id)
    battle._attack(typed_unit, [target_id], "physical", multiplier_quarters,
                 mechanic_id="dylan.first_strike", distribution="full",
                 target_shape="single")
    battle._change_energy(typed_unit, 20, "dylan.first_strike")


def luna_exposed_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = battle._living_ids("enemy")
    if not targets:
        raise ValueError("Exposed requires at least one living enemy")
    battle._change_sp(-1, "luna.exposed", typed_unit.spec.unit_id)
    action_id = battle._attack(typed_unit, targets, "mixed", engine.CHARACTER_TUNING["luna"]["skill_quarters"],
                             mechanic_id="luna.exposed", distribution="distributed",
                             target_shape="aoe")
    for target_id in targets:
        target = battle.units[target_id]
        if not target.alive:
            continue
        if len(target.exposed_stacks) < engine.LUNA_EXPOSED_MAX_STACKS:
            before_stacks = len(target.exposed_stacks)
            mark_instance_id = f"evt_{battle.sequence + 1:05d}"
            mark_instance_id = battle._emit(
                "status.applied", "luna.exposed", typed_unit.spec.unit_id, target_id,
                ["domain.status", "effect.mark", "target.enemy"],
                amount={"mark": "exposed", "stack": before_stacks + 1,
                        "maximum_stacks": engine.LUNA_EXPOSED_MAX_STACKS},
                state_change={"field": "mark_stacks.exposed",
                              "before": before_stacks,
                              "after": before_stacks + 1},
                caused_by=[action_id],
                duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                          "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                effect_instance_id=mark_instance_id)
            vulnerability_instance_id = battle.apply_vulnerability(
                target_id, engine.LUNA_EXPOSED_VULNERABILITY_PERCENT, engine.LUNA_EXPOSED_DURATION, typed_unit.spec.unit_id,
                caused_by=[mark_instance_id], mechanic_id="luna.exposed_vulnerability")
            target.exposed_stacks.append(engine.ExposedStackState(
                remaining_turns=engine.LUNA_EXPOSED_DURATION, mark_instance_id=mark_instance_id,
                vulnerability_instance_id=vulnerability_instance_id))
        else:
            for stack in target.exposed_stacks:
                before = stack.remaining_turns
                vulnerability_effect = next(
                    effect for effect in target.vulnerability_effects
                    if effect.instance_id == stack.vulnerability_instance_id)
                before_vulnerability_duration = vulnerability_effect.remaining_turns
                stack.remaining_turns = engine.LUNA_EXPOSED_DURATION
                vulnerability_effect.remaining_turns = engine.LUNA_EXPOSED_DURATION
                battle._emit("status.refreshed", "luna.exposed", typed_unit.spec.unit_id,
                           target_id, ["domain.status", "effect.mark"],
                           amount={"mark": "exposed", "remaining": engine.LUNA_EXPOSED_DURATION,
                                   "unit": "target_turns"},
                           state_change={"field": "mark_duration",
                                         "before": before, "after": engine.LUNA_EXPOSED_DURATION},
                           caused_by=[action_id],
                           duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                           effect_instance_id=stack.mark_instance_id)
                battle._emit("status.refreshed", "status.vulnerability",
                           typed_unit.spec.unit_id, target_id,
                           ["domain.status", "effect.debuff"],
                           amount={"vulnerability_percent": vulnerability_effect.percent,
                                   "remaining": engine.LUNA_EXPOSED_DURATION,
                                   "unit": "target_turns"},
                           state_change={"field": "vulnerability_duration",
                                         "before": before_vulnerability_duration,
                                         "after": engine.LUNA_EXPOSED_DURATION},
                           caused_by=[action_id],
                           duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                           effect_instance_id=stack.vulnerability_instance_id)
    battle._change_energy(typed_unit, 20, "luna.exposed")


def consume_basic_buff_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.basic_amplification_sources:
        before = typed_unit.next_basic_amplification_percent
        sources = list(typed_unit.basic_amplification_sources)
        typed_unit.next_basic_amplification_percent = 0
        typed_unit.basic_amplification_sources.clear()
        battle._emit("status.removed", "system.basic_amplification", typed_unit.spec.unit_id,
                   typed_unit.spec.unit_id, ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "next_basic_attack_used"},
                   state_change={"field": "next_basic_amplification_percent", "before": before,
                                 "after": 0},
                   caused_by=[source["instance_id"] for source in sources])


def enhance_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.enhance_stacks >= 5:
        raise ValueError("Soul can have at most five Enhance stacks")
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    action_id = battle._emit("action.resolved", "soul.enhance", typed_unit.spec.unit_id,
                            typed_unit.spec.unit_id, ["domain.resource", "effect.buff", "trigger.action"],
                            amount={"outcome": "applied"})
    battle._change_sp(-1, "soul.enhance", typed_unit.spec.unit_id)
    typed_unit.enhance_stacks += 1
    battle._emit("resource.changed", "soul.enhance", typed_unit.spec.unit_id,
               typed_unit.spec.unit_id, ["domain.resource", "effect.buff"],
               amount={"resource": "enhance_stacks", "gained": 1},
               state_change={"enhance_stacks": typed_unit.enhance_stacks},
               caused_by=[action_id])
    battle._change_energy(typed_unit, 20, "soul.enhance", caused_by=[action_id])


def sponsor_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    target = battle.units[target_id]
    if target.spec.side != typed_unit.spec.side or not target.alive or target is typed_unit:
        raise ValueError("Sponsor must target another living ally")
    battle._change_sp(-1, "dawn.sponsor", typed_unit.spec.unit_id)
    action_id = battle._emit("action.resolved", "dawn.sponsor", typed_unit.spec.unit_id,
                           target_id, ["domain.status", "effect.buff", "trigger.action"],
                           amount={"outcome": "applied"})
    battle.apply_basic_amplification(target_id, engine.CHARACTER_TUNING["dawn"]["sponsor"], typed_unit.spec.unit_id,
                                   mechanic_id="dawn.sponsor", caused_by=[action_id])
    battle._change_energy(typed_unit, engine.CHARACTER_TUNING["dawn"]["sponsor_energy"], "dawn.sponsor")
    battle._change_sp(1, "dawn.sponsor", typed_unit.spec.unit_id)


def tidal_wave_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Tidal Wave requires 1 Skill Point")
    tuning = engine.CHARACTER_TUNING["angel"]
    mode = typed_unit.tidal_wave_mode
    if mode == 0:
        targets, shape, multiplier = battle._living_ids("enemy"), "aoe", tuning["tidal_aoe_quarters"]
    elif mode == 1:
        targets, shape, multiplier = battle._blast_targets(target_id), "blast", tuning["tidal_blast_quarters"]
    else:
        targets, shape, multiplier = battle._selected_targets(typed_unit, "enemy", target_id), "single", tuning["tidal_single_quarters"]
    if not targets:
        raise ValueError("Tidal Wave requires a living enemy")
    battle._change_sp(-1, "angel.tidal_wave", typed_unit.spec.unit_id)
    battle._attack(typed_unit, targets, "magical", multiplier, mechanic_id="angel.tidal_wave",
                 distribution="full", target_shape=shape)
    typed_unit.tidal_wave_mode = (mode + 1) % 3
    battle._emit("status.changed", "angel.tidal_wave.mode", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
               ["domain.status"], state_change={"field": "tidal_wave_mode",
                                               "before": mode + 1, "after": typed_unit.tidal_wave_mode + 1})
    battle._change_energy(typed_unit, 20, "angel.tidal_wave")


def radiant_glow_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = battle._living_ids("enemy")
    if not targets:
        raise ValueError("Radiant Glow requires a living enemy")
    tuning = engine.CHARACTER_TUNING["aurora"]
    uid = typed_unit.spec.unit_id
    if typed_unit.cosmic_veil_stacks:
        before = typed_unit.cosmic_veil_stacks
        typed_unit.cosmic_veil_stacks -= 1
        battle._emit("resource.changed", "aurora.cosmic_veil", uid, uid,
                   ["domain.resource", "action.skill"],
                   amount={"resource": "cosmic_veil_stacks", "spent": 1},
                   state_change={"field": "cosmic_veil_stacks", "before": before,
                                 "after": typed_unit.cosmic_veil_stacks})
    elif battle.skill_points >= 1:
        battle._change_sp(-1, "aurora.radiant_glow", uid)
    else:
        raise ValueError("Radiant Glow requires a Skill Point or Cosmic Veil")
    action = battle._emit("action.resolved", "aurora.radiant_glow", uid, None,
                        ["trigger.action", "action.skill", "effect.dot", "target.aoe"],
                        amount={"outcome": "applied"})
    for target_id in targets:
        target = battle.units[target_id]
        previous = target.radiant_glow.get(uid)
        before = previous["stacks"] if previous else 0
        stacks = min(tuning["glow_max"], before + 1)
        instance = battle._emit("status.refreshed" if previous else "status.applied",
                              "aurora.radiant_glow", uid, target_id,
                              ["domain.status", "effect.dot", "target.enemy"],
                              amount={"stacks": stacks, "percent_per_stack": tuning["glow_percent"]},
                              state_change={"field": "radiant_glow_stacks", "before": before, "after": stacks},
                              duration={"value": tuning["glow_turns"], "unit": "target_turns",
                                        "tick_at": "turn_start", "remaining": tuning["glow_turns"]},
                              caused_by=[action])
        target.radiant_glow[uid] = {"stacks": stacks, "remaining_turns": tuning["glow_turns"],
                                    "instance_id": instance}
    battle._change_energy(typed_unit, 20, "aurora.radiant_glow")


def transfer_radiant_glow_fast(battle, target):
    cdef FastUnitState typed_unit
    if not isinstance(target, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>target
    if not typed_unit.radiant_glow:
        return
    formation = battle.formation[typed_unit.spec.side]
    index = formation.index(typed_unit.spec.unit_id)
    next_id = next((formation[(index + offset) % len(formation)]
                    for offset in range(1, len(formation))
                    if battle.units[formation[(index + offset) % len(formation)]].alive), None)
    effects = list(typed_unit.radiant_glow.items())
    typed_unit.radiant_glow.clear()
    if next_id is None:
        return
    recipient = battle.units[next_id]
    for source_id, glow in effects:
        transferred = engine.round_ratio(glow["stacks"], 2)
        existing = recipient.radiant_glow.get(source_id)
        stacks = min(engine.CHARACTER_TUNING["aurora"]["glow_max"],
                     transferred + (existing["stacks"] if existing else 0))
        remaining = max(glow["remaining_turns"], existing["remaining_turns"] if existing else 0)
        instance = battle._emit("status.transferred", "aurora.radiant_glow", source_id, next_id,
                              ["domain.status", "effect.dot", "trigger.reaction"],
                              amount={"from": typed_unit.spec.unit_id, "transferred_stacks": transferred,
                                      "stacks": stacks, "remaining_turns": remaining},
                              caused_by=[glow["instance_id"]])
        recipient.radiant_glow[source_id] = {"stacks": stacks, "remaining_turns": remaining,
                                               "instance_id": instance}


def prismatic_field_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    tuning = engine.CHARACTER_TUNING["aurora"]
    uid = typed_unit.spec.unit_id
    battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "aurora.prismatic_field")
    before = typed_unit.cosmic_veil_stacks
    typed_unit.cosmic_veil_stacks = tuning["veil_stacks"]
    battle._emit("resource.changed", "aurora.cosmic_veil", uid, uid, ["domain.resource"],
               amount={"resource": "cosmic_veil_stacks"},
               state_change={"field": "cosmic_veil_stacks", "before": before,
                             "after": typed_unit.cosmic_veil_stacks})
    typed_unit.prismatic_field_turns = tuning["field_turns"]
    typed_unit.prismatic_field_applied_turn = battle.turn_counter if battle.active_actor_id == uid else -1
    for ally_id in battle.formation[typed_unit.spec.side]:
        battle.units[ally_id].field_attack_bonuses[uid] = tuning["field_attack"]
    action = battle._emit("action.resolved", "aurora.prismatic_field", uid, None,
                        ["trigger.action", "action.ultimate"], amount={"outcome": "applied"})
    event = battle._emit("status.applied", "aurora.prismatic_field", uid, uid,
                       ["domain.status", "action.ultimate", "effect.buff", "effect.attack_boost", "target.team"],
                       amount={"attack_percent": tuning["field_attack"]},
                       duration={"value": tuning["field_turns"], "unit": "source_turns",
                                 "tick_at": "turn_end", "remaining": tuning["field_turns"]},
                       caused_by=[action])
    battle._aurora_advance(typed_unit, event, "ultimate")


def aurora_advance_fast(battle, actor, cause, reason):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    percent = engine.CHARACTER_TUNING["aurora"]["advance"]
    before = typed_unit.action_progress
    typed_unit.action_progress += Fraction(percent, 100)
    uid = typed_unit.spec.unit_id
    battle._emit("turn.progress_changed", "aurora.prismatic_field", uid, uid,
               ["domain.turn_order", "effect.action_advance", "target.self"],
               amount={"action_advance_percent": percent, "reason": reason},
               state_change={"field": "action_progress", "before": str(before),
                             "after": str(typed_unit.action_progress)}, caused_by=[cause])
    if before < 1 <= typed_unit.action_progress:
        battle._emit("turn.ready", "aurora.prismatic_field", uid, uid,
                   ["domain.turn_order", "trigger.action_advance"],
                   amount={"action_progress": str(typed_unit.action_progress)}, caused_by=[cause])


def trigger_prismatic_field_fast(battle, attacker, cause):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    if not typed_unit.alive:
        return
    for uid in battle.formation[typed_unit.spec.side]:
        source = battle.units[uid]
        if uid != typed_unit.spec.unit_id and source.alive and source.prismatic_field_turns:
            battle._aurora_advance(source, cause, "ally_attack")


def monsoon_spring_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = [uid for uid in battle._living_ids("ally") if uid != typed_unit.spec.unit_id]
    tuning = engine.CHARACTER_TUNING["angel"]
    battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "angel.monsoon_spring")
    before = typed_unit.current_hp
    drained = min(max(0, before - 1), engine.round_ratio(before * tuning["drain"], 100))
    typed_unit.current_hp -= drained
    event = battle._emit("health.drain", "angel.monsoon_spring", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                       ["domain.health", "effect.drain", "effect.toll"],
                       amount={"applied": drained, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before, "after": typed_unit.current_hp})
    for uid in targets:
        battle.heal_flat(uid, drained, typed_unit.spec.unit_id, "angel.monsoon_spring", caused_by=[event])
    previous = typed_unit.empowered_hydration_turns
    typed_unit.empowered_hydration_turns = tuning["hydration_turns"]
    battle._emit("status.applied", "angel.hydration.empowered", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
               ["domain.status", "effect.buff", "effect.heal"],
               amount={"percent": tuning["empowered_hydration"], "remaining": typed_unit.empowered_hydration_turns},
               state_change={"field": "empowered_hydration_turns", "before": previous,
                             "after": typed_unit.empowered_hydration_turns}, caused_by=[event])


def blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1 or not battle._can_blood_shield(typed_unit):
        raise ValueError("Blood Shield requires 1 SP and enough HP to survive Drain")
    cost = engine.round_ratio(typed_unit.spec.stats.hp, 5)
    activation = battle._emit("action.resolved", "logan.blood_shield", typed_unit.spec.unit_id,
                            None, ["trigger.action", "target.allies", "effect.shield"],
                            amount={"outcome": "activated", "hp_cost": cost})
    battle._change_sp(-1, "logan.blood_shield", typed_unit.spec.unit_id)
    before = typed_unit.current_hp
    typed_unit.current_hp -= cost
    drain = battle._emit("health.drain", "logan.blood_shield", typed_unit.spec.unit_id,
                       typed_unit.spec.unit_id, ["domain.health", "effect.toll", "effect.drain"],
                       amount={"percent": 20, "maximum_hp": typed_unit.spec.stats.hp,
                               "paid": cost, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before,
                                     "after": typed_unit.current_hp}, caused_by=[activation])
    if "logan.blood_shield.protection" not in typed_unit.spec.disabled_mechanics:
        for uid in battle._living_ids("ally"):
            battle.grant_shield(uid, cost, typed_unit.spec.unit_id, caused_by=[drain])


def ultimate_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive or typed_unit.stunned_turns:
        raise ValueError("A downed or stunned unit cannot use an Ultimate")
    if typed_unit.energy < typed_unit.spec.ultimate_cost:
        raise ValueError("Not enough Ultimate energy")
    if typed_unit.spec.character == "shade":
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "shade.desolated_prison")
        typed_unit.desolated_prison_turns = engine.CHARACTER_TUNING["shade"]["desolated_prison_turns"]
        typed_unit.desolated_prison_applied_turn = battle.turn_counter if battle.active_actor_id == typed_unit.spec.unit_id else -1
        battle._emit("status.applied", "shade.desolated_prison", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                   ["domain.status", "effect.buff", "action.ultimate"],
                   amount={"turns": typed_unit.desolated_prison_turns},
                   duration={"value": typed_unit.desolated_prison_turns, "unit": "target_turns",
                             "tick_at": "turn_end", "remaining": typed_unit.desolated_prison_turns})
    elif typed_unit.spec.character == "soul" and typed_unit.energy >= typed_unit.spec.ultimate_cost:
        targets = battle._living_ids("enemy")
        if not targets:
            raise ValueError("Lethal Slash requires at least one living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "soul.lethal_slash")
        action_id = battle._attack(typed_unit, targets, "true", engine.CHARACTER_TUNING["soul"]["ultimate_quarters"],
                     mechanic_id="soul.lethal_slash", distribution="full",
                     trigger_follow_up=False, target_shape="aoe")
        before = typed_unit.follow_up_charges
        typed_unit.follow_up_charges = 5
        battle._emit("resource.changed", "soul.lethal_slash", typed_unit.spec.unit_id,
                   typed_unit.spec.unit_id, ["domain.resource", "trigger.reaction"],
                   amount={"resource": "follow_up_charges", "set_to": 5},
                   state_change={"field": "follow_up_charges", "before": before, "after": 5},
                   caused_by=[action_id])
    elif typed_unit.spec.character == "dawn":
        if (target_id is None or target_id == typed_unit.spec.unit_id or target_id not in battle.units
                or battle.units[target_id].spec.side != typed_unit.spec.side or not battle.units[target_id].alive):
            raise ValueError("Investment requires another living ally target")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "dawn.investment_ultimate")
        if "dawn.investment_ultimate" in typed_unit.spec.disabled_mechanics:
            battle._emit("action.resolved", "dawn.investment_ultimate",
                       typed_unit.spec.unit_id, target_id, ["trigger.action"],
                       amount={"outcome": "benchmark_suppressed"})
            return
        advance = "dawn.investment_ultimate.advance" not in typed_unit.spec.disabled_mechanics
        restore = "dawn.investment_ultimate.sp" not in typed_unit.spec.disabled_mechanics
        energy = advance and "dawn.investment_ultimate.energy" not in typed_unit.spec.disabled_mechanics
        target = battle.units[target_id]
        action_id = battle._emit("action.resolved", "dawn.investment_ultimate",
                               typed_unit.spec.unit_id, target_id,
                               ["trigger.action", "effect.action_advance", "effect.buff"],
                               amount={"outcome": "applied", "action_advance_percent": 100 if advance else 0,
                                       "skill_points_restored": engine.CHARACTER_TUNING["dawn"]["investment_sp"] if restore else 0,
                                       "target_energy": engine.CHARACTER_TUNING["dawn"]["investment_energy"] if energy else 0})
        if advance:
            before = target.action_progress
            target.action_progress += 1
            battle._emit("turn.progress_changed", "dawn.investment_ultimate", typed_unit.spec.unit_id,
                       target_id, ["domain.turn_order", "effect.action_advance", "target.ally"],
                       amount={"action_advance_percent": 100},
                       state_change={"field": "action_progress",
                                     "before": f"{before.numerator}/{before.denominator}",
                                     "after": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                       caused_by=[action_id])
            if before < 1 <= target.action_progress:
                battle._emit("turn.ready", "dawn.investment_ultimate", target_id,
                           target_id, ["domain.turn_order", "trigger.action_advance"],
                           amount={"action_progress": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                           caused_by=[action_id])
        if energy:
            battle._change_energy(target, engine.CHARACTER_TUNING["dawn"]["investment_energy"], "dawn.investment_ultimate.energy",
                                typed_unit.spec.unit_id, caused_by=[action_id])
        if restore:
            battle._change_sp(engine.CHARACTER_TUNING["dawn"]["investment_sp"], "dawn.investment_ultimate", typed_unit.spec.unit_id)
    elif typed_unit.spec.character == "dylan":
        targets = battle._living_ids("enemy")
        if not targets:
            raise ValueError("Ambush requires at least one living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "dylan.ambush")
        action_id = battle._attack(typed_unit, targets, "physical", engine.CHARACTER_TUNING["dylan"]["ultimate_quarters"],
                                 mechanic_id="dylan.ambush", distribution="full",
                                 target_shape="aoe")
        before = typed_unit.action_progress
        typed_unit.action_progress += 1
        battle._emit("turn.progress_changed", "dylan.ambush", typed_unit.spec.unit_id,
                   typed_unit.spec.unit_id,
                   ["domain.turn_order", "effect.action_advance", "target.self"],
                   amount={"action_advance_percent": 100},
                   state_change={"field": "action_progress",
                                 "before": f"{before.numerator}/{before.denominator}",
                                 "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"},
                   caused_by=[action_id])
        if before < 1 <= typed_unit.action_progress:
            battle._emit("turn.ready", "dylan.ambush", typed_unit.spec.unit_id,
                       typed_unit.spec.unit_id,
                       ["domain.turn_order", "trigger.action_advance"],
                       amount={"action_progress": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"},
                       caused_by=[action_id])
    elif typed_unit.spec.character == "aurora":
        battle._prismatic_field(typed_unit)
    elif typed_unit.spec.character == "angel":
        battle._monsoon_spring(typed_unit)
    elif typed_unit.spec.character == "lily":
        targets = battle._living_ids("enemy")
        if not targets:
            raise ValueError("Primordial Energy requires a living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "lily.primordial_energy")
        action = battle._attack(typed_unit, targets, "magical", engine.CHARACTER_TUNING["lily"]["ultimate_quarters"], mechanic_id="lily.primordial_energy",
                              distribution="full", target_shape="aoe")
        battle._lily_amplify(typed_unit, action)
    elif typed_unit.spec.character == "tsunade":
        targets = battle._living_ids("enemy")
        if not targets:
            raise ValueError("Thrash requires at least one living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "tsunade.thrash")
        attack = battle._attack(typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["ultimate_quarters"], mechanic_id="tsunade.thrash",
                              distribution="full", target_shape="aoe")
        success, event = battle._tsunade_roll(typed_unit, "tsunade.thrash.attack_boost", engine.CHARACTER_TUNING["tsunade"]["boost_chance"],
                                             typed_unit.spec.unit_id)
        if success and typed_unit.alive:
            battle._tsunade_boost(typed_unit, event)
    elif typed_unit.spec.character == "logan":
        targets = battle._living_ids("enemy")
        if not targets:
            raise ValueError("Blood Thirst requires at least one living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "logan.blood_thirst")
        battle._empower_blood_pact(typed_unit)
        action = battle._attack(typed_unit, targets, "magical", engine.CHARACTER_TUNING["logan"]["ultimate_quarters"],
                              mechanic_id="logan.blood_thirst", distribution="full",
                              target_shape="aoe")
        if typed_unit.alive:
            if "logan.blood_thirst.taunt" not in typed_unit.spec.disabled_mechanics:
                for uid in battle._living_ids("enemy"):
                    battle.apply_taunt(uid, engine.CHARACTER_TUNING["logan"]["taunt"], engine.CHARACTER_TUNING["logan"]["taunt_turns"], typed_unit.spec.unit_id, refresh=True,
                                     caused_by=[action])
    elif typed_unit.spec.character == "luna":
        if not battle._living_ids("enemy"):
            raise ValueError("Meteor Shower requires at least one living enemy")
        battle._change_energy(typed_unit, -typed_unit.spec.ultimate_cost, "luna.meteor_shower")
        before = typed_unit.meteor_shower_charges
        typed_unit.meteor_shower_charges = 3
        activation_id = battle._emit(
            "action.resolved", "luna.meteor_shower", typed_unit.spec.unit_id,
            typed_unit.spec.unit_id,
            ["domain.resource", "effect.buff", "trigger.action"],
            amount={"outcome": "activated", "charges_refilled": 3,
                    "immediate_launch_uses_charge": True},
            state_change={"field": "meteor_shower_charges", "before": before,
                          "after": typed_unit.meteor_shower_charges})
        typed_unit.meteor_shower_instance_id = activation_id
        battle._launch_meteor_shower_attack(typed_unit, caused_by=[activation_id])
    else:
        raise ValueError("This unit has no implemented Ultimate")


def launch_meteor_shower_attack_fast(battle, actor, caused_by):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.meteor_shower_charges <= 0 or not typed_unit.alive:
        return
    targets = battle._living_ids("enemy")
    if not targets:
        return
    before = typed_unit.meteor_shower_charges
    typed_unit.meteor_shower_charges -= 1
    charge_event = battle._emit(
        "resource.changed", "luna.meteor_shower", typed_unit.spec.unit_id,
        typed_unit.spec.unit_id, ["domain.resource", "trigger.reaction"],
        amount={"resource": "meteor_shower_charges", "spent": 1},
        state_change={"field": "meteor_shower_charges", "before": before,
                      "after": typed_unit.meteor_shower_charges},
        caused_by=caused_by)
    battle._attack(typed_unit, targets, "mixed", engine.CHARACTER_TUNING["luna"]["meteor_quarters"],
                 mechanic_id="luna.meteor_shower", distribution="distributed",
                 target_shape="aoe", caused_by=[*caused_by, charge_event])
    if typed_unit.meteor_shower_charges == 0:
        typed_unit.meteor_shower_instance_id = None


def attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, distribution, target_shape=None, trigger_follow_up=True, echo_percent=None, echo_source_id=None, damage_increase_percent=0, amplification_sources=None, caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = [battle.units[uid] for uid in target_ids if battle.units[uid].alive]
    if not targets:
        raise ValueError("Attack requires at least one living target")
    sources = list(amplification_sources or [])
    next_magical = (list(typed_unit.next_magical_amplification_sources)
                    if damage_type == "magical" else [])
    sources.extend(next_magical)
    if damage_type == "magical" and typed_unit.magical_amplification_turns:
        sources.append({"source_id": typed_unit.spec.unit_id, "percent": 25,
                        "instance_id": typed_unit.magical_amplification_instance})
    if mechanic_id.endswith(".basic_attack"):
        sources.extend(typed_unit.basic_amplification_sources)
    if damage_increase_percent < 0:
        raise ValueError("Damage increase cannot be negative")
    base = engine.round_ratio(typed_unit.damage_attack * multiplier_quarters, 4)
    increased = engine.round_ratio(base * (100 + damage_increase_percent), 100)
    amplification = sum(source["percent"] for source in sources)
    total = engine.round_ratio(increased * (100 + amplification), 100)
    if distribution == "distributed" and len(targets) > 1:
        base, remainder = divmod(total, len(targets))
        amounts = [base + (1 if i < remainder else 0) for i in range(len(targets))]
    else:
        amounts = [total] * len(targets)
    if target_shape is None:
        target_shape = "single" if len(targets) == 1 else "aoe"
    redirect = battle._taunt_redirects.pop(typed_unit.spec.unit_id, None)
    context_tags = [f"target.{target_shape}", f"distribution.{distribution}"]
    ricochet_trigger = (
        typed_unit.spec.side == "ally" and
        any(target.marks.get("ricochet", 0) > 0 for target in targets)
    )
    action_id = battle._emit("action.resolved", mechanic_id, typed_unit.spec.unit_id, None,
                           ["trigger.action", f"damage.{damage_type}", *context_tags],
                           amount=(None if battle.minimal_events else
                                   {"outcome": "hit", "target_ids": target_ids,
                                   "multiplier_quarters": multiplier_quarters,
                                   "damage_distribution": distribution,
                                   "taunt_redirect": redirect}),
                           caused_by=caused_by, damage_type=damage_type,
                           target_shape=target_shape,
                           damage_distribution=distribution,
                           multiplier_quarters=multiplier_quarters)
    affected: list[str] = []
    source_damage_applied: list[tuple[str, int]] = []
    source_damage_events: list[str] = []
    reflect_hits: list[tuple[UnitState, str, int, int]] = []
    for target_index, (target, amount) in enumerate(zip(targets, amounts)):
        had_lethality_mark = (
            typed_unit.spec.character == "dylan" and
            target.spec.side == "enemy" and
            target.marks.get("lethality", 0) > 0
        )
        hit = (engine._resolve_hit_fast(battle, typed_unit, target, amount, damage_type, action_id)
               if battle._fast_state and engine._resolve_hit_fast else NotImplemented)
        if hit is not NotImplemented:
            final_damage, critical, remaining_damage, applied, knockout = hit
        else:
            after_defense, defense_factor = battle._apply_defense(
                typed_unit, target, amount, damage_type)
            vulnerability_percent = target.vulnerability_percent
            fortified = min(50, target.fortified_percent)
            adjusted = (engine._native_adjust_damage(after_defense, vulnerability_percent, fortified)
                        if battle.minimal_events and engine._native_adjust_damage else NotImplemented)
            if adjusted is NotImplemented:
                after_vulnerability = engine.round_ratio(after_defense * (100 + vulnerability_percent), 100)
                before_critical = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
            else:
                after_vulnerability, before_critical = adjusted
            final_damage, critical = battle._critical_damage(typed_unit.spec.unit_id, before_critical)
            remaining_damage = battle._absorb_shields(target, final_damage, action_id)
            applied = min(target.current_hp, remaining_damage)
            before = target.current_hp
            target.current_hp -= applied
            if target.current_hp == 0:
                if target.spec.side == "ally":
                    target.downed = True
                    knockout = "unit.knocked_out"
                else:
                    target.removed = True
                    knockout = "unit.removed"
            else:
                knockout = None
        damage_event_id = battle._emit("health.damage", mechanic_id, typed_unit.spec.unit_id, target.spec.unit_id,
                   ["domain.health", "effect.damage", f"damage.{damage_type}",
                    "metric.hp_loss", f"target.{target.spec.side}",
                    *(["effect.critical"] if critical else []), *context_tags],
                   amount=({"applied": applied, "shield_absorbed": final_damage - remaining_damage}
                           if battle.minimal_events else
                          {"calculated": amount, "critical": critical,
                           "critical_multiplier": str(float(battle._critical_multiplier(typed_unit.spec.unit_id))) if critical else "1.0",
                           "damage_increase_percent": damage_increase_percent,
                           "amplification_percent": amplification,
                           "damage_before_amplification": increased,
                           "prevented": max(0, amount - after_defense),
                           "after_defense": after_defense,
                           "vulnerability_percent": vulnerability_percent,
                           "vulnerability_bonus": after_vulnerability - after_defense,
                           "final_before_hp_cap": final_damage,
                           "fortified_percent": fortified,
                           "fortified_prevented": after_vulnerability - before_critical,
                           "bonus_damage": max(0, after_vulnerability - amount),
                           "defense_factor": {
                               "numerator": defense_factor.numerator,
                               "denominator": defense_factor.denominator},
                           "attacker_attack": typed_unit.effective_attack,
                           "damage_attack": typed_unit.damage_attack,
                           "physical_defense": target.spec.stats.physical_defense,
                           "magical_defense": target.spec.stats.magical_defense,
                           "shield_absorbed": final_damage - remaining_damage,
                           "overkill": remaining_damage - applied, "applied": applied,
                           "damage_type": damage_type, "target_shape": target_shape,
                           "damage_distribution": distribution,
                           "multiplier_quarters": multiplier_quarters, "unit": "HP"}),
                   state_change=(None if battle.minimal_events else
                                 {"field": "current_hp", "before": before,
                                  "after": target.current_hp}), caused_by=[action_id],
                   damage_type=damage_type, target_shape=target_shape,
                   damage_distribution=distribution,
                   multiplier_quarters=multiplier_quarters)
        source_damage_events.append(damage_event_id)
        if target.reflect_effects or final_damage > remaining_damage:
            reflect_hits.append((target, damage_event_id, applied, final_damage - remaining_damage))
        if knockout:
            battle._emit(knockout, mechanic_id, typed_unit.spec.unit_id, target.spec.unit_id,
                       ["domain.health", "effect.knockout"], caused_by=[action_id])
            battle._remove_source_taunts(target)
        if typed_unit.spec.character == "dylan" and target.spec.side == "enemy":
            battle._resolve_lethality(typed_unit, target, had_lethality_mark, action_id,
                                    critical=critical)
        affected.append(target.spec.unit_id)
        source_damage_applied.append((target.spec.unit_id, applied))
        if target.spec.side == "ally":
            battle._change_energy(target, 5, "trigger.hit", typed_unit.spec.unit_id)
    for defender, hit_id, hp_lost, shield_absorbed in reflect_hits:
        battle._on_attack_received(typed_unit, defender, hit_id, hp_lost, shield_absorbed)
    battle._siphon(typed_unit, sum(value for _, value in source_damage_applied), action_id)
    if typed_unit.spec.character == "luna":
        for target_id in affected:
            target = battle.units[target_id]
            if target.alive and target.spec.side == "enemy":
                battle._apply_ricochet_mark(typed_unit, target, action_id)
    if next_magical:
        for source in next_magical:
            if source in typed_unit.next_magical_amplification_sources:
                typed_unit.next_magical_amplification_sources.remove(source)
        battle._emit("status.removed", "system.next_magical_amplification",
                   typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                   ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "next_magical_attack_used"},
                   caused_by=[s["instance_id"] for s in next_magical])
    if ricochet_trigger:
        battle._resolve_ricochet(typed_unit, source_damage_applied, damage_type, action_id,
                               source_damage_events)
    if echo_percent is not None:
        battle.apply_echo(echo_source_id or typed_unit.spec.unit_id, source_damage_events, echo_percent)
    if trigger_follow_up and typed_unit.spec.side == "ally" and typed_unit.spec.character != "soul":
        battle._trigger_soul_follow_up(affected, action_id)
    battle._trigger_shade_desolated_prison(typed_unit, action_id)
    if (typed_unit.spec.character == "tsunade" and mechanic_id in {
            "tsunade.basic_attack", "tsunade.body_slam", "tsunade.thrash"}):
        if any(battle.units[uid].spec.side != typed_unit.spec.side for uid in affected):
            battle._momentum(typed_unit, 1, action_id, "attack_action")
    for uid in dict.fromkeys(affected):
        target = battle.units[uid]
        if target.spec.character == "tsunade" and target.spec.side != typed_unit.spec.side:
            battle._momentum(target, 1, action_id, "attacked_by_entity", percent=10)
    battle._trigger_prismatic_field(typed_unit, action_id)
    return action_id


def apply_ricochet_mark_fast(battle, actor, target, caused_by):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if target.marks.get("ricochet", 0) > 0:
        return
    instance_id = f"evt_{battle.sequence + 1:05d}"
    instance_id = battle._emit(
        "status.applied", "luna.ricochet", typed_unit.spec.unit_id,
        target.spec.unit_id,
        ["domain.status", "effect.mark", "target.enemy"],
        amount={"mark": "ricochet", "duration": 2,
                "unit": "target_turns", "refresh_on_reapplication": False},
        state_change={"field": "marks.ricochet", "before": 0, "after": 2},
        caused_by=[caused_by],
        duration={"value": 2, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": 2},
        effect_instance_id=instance_id)
    target.marks["ricochet"] = 2
    target.mark_instance_ids["ricochet"] = instance_id
    target.ricochet_owner_id = typed_unit.spec.unit_id


def resolve_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    owners = {battle.units[uid].ricochet_owner_id for uid, _ in source_damage
              if battle.units[uid].marks.get("ricochet", 0) > 0}
    for owner_id in sorted(owner for owner in owners
                           if owner is not None and owner != typed_unit.spec.unit_id):
        battle._resolve_owned_ricochet(battle.units[owner_id], source_damage,
                                    damage_type, caused_by, damage_events)


def resolve_owned_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    ricochet_amount = sum(
        engine.round_ratio(applied, 10) for _, applied in source_damage)
    if ricochet_amount <= 0:
        return
    recipients = [battle.units[uid] for uid in battle._living_ids("enemy")
                  if battle.units[uid].marks.get("ricochet", 0) > 0
                  and battle.units[uid].ricochet_owner_id == typed_unit.spec.unit_id]
    if not recipients:
        return
    reaction_id = battle._emit(
        "action.resolved", "luna.ricochet", typed_unit.spec.unit_id, None,
        ["trigger.reaction", f"damage.{damage_type}", "target.aoe",
         "distribution.full"],
        amount={"outcome": "triggered", "source_damage_percent": 10,
                "source_damage_total": sum(value for _, value in source_damage),
                "source_targets": [uid for uid, _ in source_damage]},
        caused_by=[caused_by], damage_type=damage_type,
        target_shape="aoe", damage_distribution="full")
    total_hp_lost = 0
    for target in recipients:
        before = target.current_hp
        vulnerability_percent = target.vulnerability_percent
        final_amount = engine.round_ratio(ricochet_amount * (100 + vulnerability_percent), 100)
        final_amount = engine.round_ratio(final_amount * (100 - min(50, target.fortified_percent)), 100)
        remaining_damage = battle._absorb_shields(target, final_amount, reaction_id)
        applied = min(before, remaining_damage)
        total_hp_lost += applied
        target.current_hp -= applied
        if target.current_hp == 0:
            if target.spec.side == "ally":
                target.downed = True
                knockout = "unit.knocked_out"
            else:
                target.removed = True
                knockout = "unit.removed"
        else:
            knockout = None
        battle._emit(
            "health.damage", "luna.ricochet", typed_unit.spec.unit_id,
            target.spec.unit_id,
            ["domain.health", "effect.damage", f"damage.{damage_type}",
             "metric.hp_loss", f"target.{target.spec.side}", "target.aoe",
             "distribution.full", "trigger.reaction"],
            amount={"calculated": ricochet_amount,
                    "after_defense": ricochet_amount,
                    "defense_ignored": True,
                    "vulnerability_percent": vulnerability_percent,
                    "final_before_hp_cap": final_amount,
                    "prevented": 0,
                    "shield_absorbed": final_amount - remaining_damage,
                    "overkill": remaining_damage - applied,
                    "applied": applied,
                    "source_damage_percent": 10,
                    "source_damage_total": sum(value for _, value in source_damage),
                    "unit": "HP"},
            state_change={"field": "current_hp", "before": before,
                          "after": target.current_hp},
            caused_by=[reaction_id], damage_type=damage_type,
            target_shape="aoe", damage_distribution="full")
        if knockout:
            battle._emit(knockout, "luna.ricochet", typed_unit.spec.unit_id,
                       target.spec.unit_id,
                       ["domain.health", "effect.knockout"],
                       caused_by=[reaction_id])
            battle._remove_source_taunts(target)
    battle._siphon(typed_unit, total_hp_lost, reaction_id)


def resolve_reflect_fast(battle, attacker, defender, damage_event_id, absorbed):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    if absorbed <= 0 or not typed_unit.alive or typed_unit is defender:
        return
    for effect in defender.reflect_effects:
        if not typed_unit.alive:
            break
        amount = engine.round_ratio(absorbed * effect.percent, 100)
        if not amount:
            continue
        reaction = battle._emit(
            "action.resolved", "mechanic.reflect", defender.spec.unit_id, typed_unit.spec.unit_id,
            ["trigger.reaction", "effect.reflect", "damage.true"],
            amount={"source_damage": absorbed, "reflect_percent": effect.percent,
                    "requested": amount, "grant_source_id": effect.source_id},
            caused_by=[damage_event_id, effect.instance_id])
        lost = battle._fixed_hp_damage(typed_unit, amount, defender.spec.unit_id, "mechanic.reflect",
                                     caused_by=[reaction], reaction=True)
        battle._siphon(defender, lost, reaction)


def on_attack_received_fast(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    battle._resolve_reflect(typed_unit, defender, damage_event_id, hp_lost + shield_absorbed)


def siphon_fast(battle, actor, hp_lost, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.side != "ally" or not typed_unit.alive or hp_lost <= 0:
        return
    sources = [uid for uid in battle.formation["ally"]
               if battle.units[uid].spec.character == "logan"
               and "logan.blood_pact" not in battle.units[uid].spec.disabled_mechanics]
    if not sources:
        return
    tuning = engine.CHARACTER_TUNING["logan"]
    percent = sum(tuning["empowered_siphon"] if uid in typed_unit.blood_pact_boosts
                  else tuning["siphon"] for uid in sources)
    requested = engine.round_ratio(hp_lost * percent, 100)
    before = typed_unit.current_hp
    applied = min(requested, max(0, typed_unit.spec.stats.hp - before))
    typed_unit.current_hp += applied
    battle._emit("health.heal", "logan.blood_pact", sources[0], typed_unit.spec.unit_id,
               ["domain.health", "effect.siphon", "effect.heal", "metric.hp_restored"],
               amount={"source_hp_lost": hp_lost, "percent": percent,
                       "source_ids": sources, "requested": requested,
                       "applied": applied, "unapplied": requested - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit.current_hp}, caused_by=[cause])


def empower_blood_pact_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if "logan.blood_pact" in typed_unit.spec.disabled_mechanics:
        return
    tuning = engine.CHARACTER_TUNING["logan"]
    for uid in battle._living_ids("ally"):
        ally = battle.units[uid]
        source = typed_unit.spec.unit_id
        existing = ally.blood_pact_boosts.get(source)
        instance = existing["instance_id"] if existing else f"evt_{battle.sequence + 1:05d}"
        ally.blood_pact_boosts[source] = {
            "remaining_turns": tuning["siphon_turns"],
            "applied_turn": battle.turn_counter if battle.active_actor_id == uid else -1,
            "instance_id": instance,
        }
        battle._emit("status.refreshed" if existing else "status.applied",
                   "logan.blood_pact.empowered", source, uid,
                   ["domain.status", "effect.buff", "effect.siphon"],
                   amount={"percent": tuning["empowered_siphon"]},
                   duration={"value": tuning["siphon_turns"], "unit": "target_turns",
                             "tick_at": "turn_end", "remaining": tuning["siphon_turns"]},
                   effect_instance_id=instance)


def fixed_hp_damage_fast(battle, target, amount, source_id, mechanic_id, *, caused_by=None, amount_extra=None, distributed=False, reaction=False):
    cdef FastUnitState typed_unit
    if not isinstance(target, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>target
    """Resolve fixed True damage, including Vulnerability and Fortified."""
    if not typed_unit.alive:
        return 0
    after_vulnerability = engine.round_ratio(amount * (100 + typed_unit.vulnerability_percent), 100)
    fortified = min(50, typed_unit.fortified_percent)
    final = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
    critical = False
    if mechanic_id == "status.bleed":
        final, critical = battle._critical_damage(source_id, final)
    before = typed_unit.current_hp
    remaining = battle._absorb_shields(typed_unit, final, (caused_by or ["system"])[0])
    applied = min(before, remaining)
    typed_unit.current_hp -= applied
    if not typed_unit.current_hp:
        if typed_unit.spec.side == "ally":
            typed_unit.downed = True
        else:
            typed_unit.removed = True
    context = (["target.aoe", "distribution.distributed", "trigger.reaction"] if distributed
               else ["trigger.reaction"] if reaction else [])
    battle._emit("health.damage", mechanic_id, source_id, typed_unit.spec.unit_id,
               ["domain.health", "effect.damage", "damage.true", "metric.hp_loss",
                f"target.{typed_unit.spec.side}", *(["effect.critical"] if critical else []), *context],
               amount={"calculated": amount, "critical": critical,
                       "critical_multiplier": str(float(battle._critical_multiplier(source_id))) if critical else "1.0",
                       "after_defense": amount, "applied": applied,
                       "final_before_hp_cap": final, "overkill": remaining - applied,
                       "shield_absorbed": final - remaining,
                       "fortified_percent": fortified, "unit": "HP", **(amount_extra or {})},
               state_change={"field": "current_hp", "before": before, "after": typed_unit.current_hp},
               caused_by=caused_by, damage_type="true",
               target_shape="aoe" if distributed else None,
               damage_distribution="distributed" if distributed else None)
    if not typed_unit.current_hp:
        battle._emit("unit.knocked_out" if typed_unit.downed else "unit.removed", mechanic_id,
                   source_id, typed_unit.spec.unit_id, ["domain.health", "effect.knockout"])
        battle._remove_source_taunts(typed_unit)
    return applied


def momentum_fast(battle, unit, count, cause, reason, *, percent=20):
    cdef FastUnitState typed_unit
    if not isinstance(unit, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>unit
    if (not typed_unit.alive or count <= 0
            or "tsunade.momentum" in typed_unit.spec.disabled_mechanics):
        return
    before = typed_unit.action_progress
    advance = percent * count
    typed_unit.action_progress += Fraction(advance, 100)
    battle._emit("turn.progress_changed", "tsunade.momentum", typed_unit.spec.unit_id,
               typed_unit.spec.unit_id, ["domain.turn_order", "effect.action_advance", "target.self"],
               amount={"action_advance_percent": advance, "entity_count": count, "reason": reason},
               state_change={"field": "action_progress", "before": str(before),
                             "after": str(typed_unit.action_progress)}, caused_by=[cause])
    if before < 1 <= typed_unit.action_progress:
        battle._emit("turn.ready", "tsunade.momentum", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                   ["domain.turn_order", "trigger.action_advance"],
                   amount={"action_progress": str(typed_unit.action_progress)}, caused_by=[cause])


def dylan_critical_boost_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    tuning = engine.CHARACTER_TUNING["dylan"]
    turns = tuning["critical_turns"]
    for boost in typed_unit.timed_critical_boosts:
        boost.remaining_turns = turns
        boost.applied_turn = battle.turn_counter
    if len(typed_unit.timed_critical_boosts) >= tuning["critical_max_stacks"]:
        for boost in typed_unit.timed_critical_boosts:
            battle._emit("status.refreshed", "dylan.basic_attack.critical_boost",
                       typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                       ["domain.status", "effect.buff", "stat.critical_chance"],
                       amount={"duration": turns}, effect_instance_id=boost.instance_id)
        return
    before = typed_unit.effective_critical_chance
    instance = f"evt_{battle.sequence + 1:05d}"
    typed_unit.timed_critical_boosts.append(engine.TimedCriticalBoostState(turns, instance, battle.turn_counter))
    battle._emit("status.applied", "dylan.basic_attack.critical_boost",
               typed_unit.spec.unit_id, typed_unit.spec.unit_id,
               ["domain.status", "effect.buff", "stat.critical_chance"],
               amount={"relative_percent": tuning["critical_boost"], "maximum_stacks": tuning["critical_max_stacks"]},
               state_change={"field": "critical_chance", "before": before, "after": typed_unit.effective_critical_chance},
               duration={"value": turns, "unit": "target_turns", "tick_at": "turn_end", "remaining": turns},
               effect_instance_id=instance)


def lily_amplify_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    refreshed = typed_unit.magical_amplification_turns > 0
    instance = typed_unit.magical_amplification_instance if refreshed else f"evt_{battle.sequence + 1:05d}"
    typed_unit.magical_amplification_turns = 2
    typed_unit.magical_amplification_applied_turn = (
        battle.turn_counter if battle.active_actor_id == typed_unit.spec.unit_id else -1)
    typed_unit.magical_amplification_instance = instance
    battle._emit("status.refreshed" if refreshed else "status.applied",
               "lily.primordial_energy.amplification", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
               ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
               amount={"percent": 25, "damage_type": "magical"},
               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
               caused_by=[cause], effect_instance_id=instance)
    for uid in battle._living_ids(typed_unit.spec.side):
        if uid == typed_unit.spec.unit_id:
            continue
        ally = battle.units[uid]
        existing = next((s for s in ally.next_magical_amplification_sources
                         if s["source_id"] == typed_unit.spec.unit_id), None)
        if existing:
            ally.next_magical_amplification_sources.remove(existing)
        event = battle._emit("status.refreshed" if existing else "status.applied",
                           "lily.primordial_energy.ally_amplification",
                           typed_unit.spec.unit_id, uid,
                           ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
                           amount={"percent": 25, "damage_type": "magical", "uses": 1},
                           caused_by=[cause])
        ally.next_magical_amplification_sources.append(
            {"source_id": typed_unit.spec.unit_id, "percent": 25, "instance_id": event})
