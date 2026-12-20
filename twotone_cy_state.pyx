# cython: language_level=3
"""Compact Cython state used by outcome-only battles."""
from fractions import Fraction
cdef object engine = None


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


def tick_marks_fast(battle, target):
    """Tick plain marks in insertion order and preserve their event IDs."""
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
