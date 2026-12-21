# cython: language_level=3
"""Compact Cython state used by outcome-only battles."""
from fractions import Fraction
from functools import lru_cache
cdef object engine = None
cdef object rune_module = None
cdef object enemy_module = None

# Bound stored ratios so intermediate cross-products fit signed 64-bit C integers.
cdef long long _RATIO_LIMIT = 1048576


cdef inline long long _ratio_gcd(long long a, long long b) noexcept:
    cdef long long r
    if a < 0:
        a = -a
    while b:
        r = a % b
        a = b
        b = r
    return a


cdef inline void _reduce_ratio(long long* n, long long* d) noexcept:
    cdef long long common = _ratio_gcd(n[0], d[0])
    n[0] //= common
    d[0] //= common


@lru_cache(maxsize=32768)
def advance_timeline_fast(cycle_value, tuple state):
    """Advance exact turn progress with bounded C integer arithmetic.

    Unusual values retain the reference timeline's arbitrary precision.
    """
    cdef long long n, d, speed, candidate_n, candidate_d
    cdef long long best_n = 0, best_d = 1, out_n, out_d, cycle
    cdef bint first = True
    cdef object speed_value, progress
    cdef list updated
    if (type(cycle_value) is not int or not 0 < cycle_value <= 1000000 or not state):
        return engine._advance_timeline(cycle_value, state)
    cycle = cycle_value
    for speed_value, progress in state:
        if (type(speed_value) is not int or not 0 < speed_value <= 1000
                or type(progress) is not Fraction
                or abs(progress.numerator) > _RATIO_LIMIT
                or progress.denominator > _RATIO_LIMIT):
            return engine._advance_timeline(cycle_value, state)
        speed = speed_value
        n = progress.numerator
        d = progress.denominator
        candidate_n = d - n
        candidate_d = d * speed
        if first or candidate_n * best_d < best_n * candidate_d:
            best_n = candidate_n
            best_d = candidate_d
            first = False
    if best_n <= 0:
        return Fraction(0), tuple(progress for _, progress in state)
    _reduce_ratio(&best_n, &best_d)
    elapsed = Fraction(best_n * cycle, best_d)
    updated = []
    for speed_value, progress in state:
        speed = speed_value
        n = progress.numerator
        d = progress.denominator
        out_n = n * best_d + speed * best_n * d
        out_d = d * best_d
        updated.append(Fraction(out_n, out_d))
    return elapsed, tuple(updated)


def change_sp_fast(battle, delta, mechanic_id, actor_id):
    """Clamp common Skill Point changes with bounded C integers."""
    cdef long long before, change, maximum, after
    if (type(delta) is not int or type(battle.skill_points) is not int
            or type(battle.max_skill_points) is not int
            or abs(delta) > 1152921504606846976
            or abs(battle.skill_points) > 1152921504606846976
            or abs(battle.max_skill_points) > 1152921504606846976):
        return NotImplemented
    before = battle.skill_points
    change = delta
    maximum = battle.max_skill_points
    after = before + change
    if after < 0:
        after = 0
    if after > maximum:
        after = maximum
    battle.skill_points = after
    if battle.minimal_events and battle.compact_events:
        battle._omit_event()
        return None
    battle._emit("resource.changed", mechanic_id, actor_id, None,
                 ["domain.resource"],
                 amount={"resource": "skill_points", "requested_delta": delta,
                         "applied_delta": after - before},
                 state_change={"field": "skill_points", "before": before, "after": after})
    return None


def soul_follow_up_fast(battle, target_ids, caused_by):
    """Resolve Soul's follow-up with typed charge state."""
    cdef FastUnitState soul
    cdef object value, before
    cdef list targets
    for value in battle.units.values():
        if value.spec.character == "soul" and value.alive:
            if not isinstance(value, FastUnitState):
                return NotImplemented
            soul = <FastUnitState>value
            break
    else:
        return None
    if soul.follow_up_charges <= 0:
        return None
    targets = [uid for uid in target_ids if battle.units[uid].alive]
    if not targets:
        return None
    before = soul.follow_up_charges
    soul.follow_up_charges -= 1
    battle._emit("resource.changed", "soul.follow_up", soul.spec.unit_id,
                 soul.spec.unit_id, ["domain.resource", "trigger.reaction"],
                 amount={"resource": "follow_up_charges", "spent": 1},
                 state_change={"field": "follow_up_charges", "before": before,
                               "after": soul.follow_up_charges}, caused_by=[caused_by])
    battle._attack(soul, targets, "true", engine.CHARACTER_TUNING["soul"]["follow_up_quarters"],
                   mechanic_id="soul.follow_up", distribution="full" if len(targets) == 1 else "distributed",
                   target_shape="single" if len(targets) == 1 else "aoe", trigger_follow_up=False,
                   caused_by=[caused_by])
    return None


@lru_cache(maxsize=32768)
def _advance_ratio_state(long long cycle, tuple state):
    """Cache exact native transitions for recurring speed and progress states."""
    cdef long long n, d, speed, best_n = 0, best_d = 1
    cdef long long candidate_n, candidate_d, out_n, out_d
    cdef bint first = True
    cdef list updated = []
    for speed, n, d in state:
        candidate_n = d - n
        candidate_d = d * speed
        if first or candidate_n * best_d < best_n * candidate_d:
            best_n = candidate_n
            best_d = candidate_d
            first = False
    if best_n <= 0:
        best_n = 0
        best_d = 1
    else:
        _reduce_ratio(&best_n, &best_d)
    for speed, n, d in state:
        out_n = n * best_d + speed * best_n * d
        out_d = d * best_d
        _reduce_ratio(&out_n, &out_d)
        if abs(out_n) > _RATIO_LIMIT or out_d > _RATIO_LIMIT:
            return NotImplemented
        updated.append((out_n, out_d))
    return Fraction(best_n * cycle, best_d), tuple(updated)


cdef object _advance_units_native(object cycle_value, list moving):
    """Calculate a complete timeline step before committing any unit changes."""
    cdef FastUnitState unit
    cdef object uid, value, speed_value
    cdef list state = []
    if type(cycle_value) is not int or not 0 < cycle_value <= 1000000:
        return NotImplemented
    for uid, value, speed_value in moving:
        unit = <FastUnitState>value
        if (not unit._progress_native or type(speed_value) is not int
                or not 0 < speed_value <= 1000):
            return NotImplemented
        state.append((speed_value, unit._progress_n, unit._progress_d))
    return _advance_ratio_state(cycle_value, tuple(state))


def ready_turns_fast(battle):
    """Advance the exact timeline using typed unit scans."""
    cdef FastUnitState unit
    cdef object uid, value, time_to_ready, progress, old_time, new_time
    cdef object first_boundary, last_boundary, boundary, native_step
    cdef list ready, moving, newly_ready
    cdef bint native_progress
    cdef dict units = battle.units
    if battle.active_actor_id is not None:
        raise ValueError("End the active turn before requesting a new one")
    while True:
        ready = []
        for uid, value in units.items():
            if not isinstance(value, FastUnitState):
                return NotImplemented
            unit = <FastUnitState>value
            if unit.alive and unit._progress_ready():
                ready.append(uid)
        if ready:
            return ready
        moving = []
        for uid, value in units.items():
            unit = <FastUnitState>value
            if unit.alive:
                moving.append((uid, unit, unit.effective_speed))
        if not moving:
            raise RuntimeError("No active unit has positive Speed")
        native_step = (_advance_units_native(battle.cycle_value, moving)
                       if battle.minimal_events and battle.compact_events else NotImplemented)
        native_progress = native_step is not NotImplemented
        if native_progress:
            time_to_ready, progress = native_step
        else:
            state = tuple((speed, unit.action_progress) for _, unit, speed in moving)
            time_to_ready, progress = advance_timeline_fast(battle.cycle_value, state)
        old_time = battle.elapsed_cycles
        new_time = old_time + time_to_ready
        newly_ready = []
        for (uid, value, _), progress_value in zip(moving, progress):
            unit = <FastUnitState>value
            if native_progress:
                if not unit._progress_ready() and progress_value[0] >= progress_value[1]:
                    newly_ready.append((uid, None))
                unit._set_progress_ratio(progress_value[0], progress_value[1])
            else:
                if unit.action_progress < 1 <= progress_value:
                    newly_ready.append((uid, progress_value))
                unit.action_progress = progress_value
        for uid, progress_value in newly_ready:
            if battle.minimal_events and battle.compact_events:
                battle._omit_event()
                continue
            battle._emit("turn.ready", "system.turn", uid, uid,
                         ["domain.turn_order", "trigger.action"],
                         amount=(None if battle.minimal_events else
                                 {"action_progress": f"{progress_value.numerator}/{progress_value.denominator}"}))
        first_boundary = old_time.numerator // old_time.denominator + 1
        last_boundary = new_time.numerator // new_time.denominator
        for boundary in range(first_boundary, last_boundary + 1):
            battle.elapsed_cycles = Fraction(boundary)
            if battle.minimal_events and battle.compact_events:
                battle._omit_event()
                battle._omit_event()
                continue
            battle._emit("cycle.ended", "system.cycle", None, None,
                         ["domain.turn_order", "trigger.cycle_end"],
                         amount={"cycle_number": boundary}, cycle_number=boundary)
            battle._emit("cycle.started", "system.cycle", None, None,
                         ["domain.turn_order", "trigger.cycle_start"],
                         amount={"cycle_number": boundary + 1}, cycle_number=boundary + 1)
        battle.elapsed_cycles = new_time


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


cdef class _NativeEffect:
    """Base for native combat effects with dataclass-compatible equality."""
    def record(self):
        raise NotImplementedError

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        if type(self) is not type(other):
            return NotImplemented
        equal = self.record() == other.record()
        return equal if op == 2 else not equal

cdef class NativeExposedStackState(_NativeEffect):
    cdef public long long remaining_turns
    cdef public object mark_instance_id
    cdef public object vulnerability_instance_id

    def __init__(self, remaining_turns, mark_instance_id, vulnerability_instance_id):
        self.remaining_turns = remaining_turns
        self.mark_instance_id = mark_instance_id
        self.vulnerability_instance_id = vulnerability_instance_id

    def record(self):
        return {
            "remaining_turns": self.remaining_turns,
            "mark_instance_id": self.mark_instance_id,
            "vulnerability_instance_id": self.vulnerability_instance_id,
        }

cdef class NativeVulnerabilityState(_NativeEffect):
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id

    def __init__(self, percent, remaining_turns, instance_id, source_id):
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id

    def record(self):
        return {
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
        }

cdef class NativeShredState(_NativeEffect):
    cdef public object kind
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id
    cdef public object stack_group

    def __init__(self, kind, percent, remaining_turns, instance_id, source_id, stack_group=None):
        self.kind = kind
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id
        self.stack_group = stack_group

    def record(self):
        return {
            "kind": self.kind,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
            "stack_group": self.stack_group,
        }

cdef class NativeTimedAttackBoostState(_NativeEffect):
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id
    cdef public long long applied_turn

    def __init__(self, percent, remaining_turns, instance_id, source_id, applied_turn):
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
            "applied_turn": self.applied_turn,
        }

cdef class NativeTimedCriticalBoostState(_NativeEffect):
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public long long applied_turn

    def __init__(self, remaining_turns, instance_id, applied_turn):
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "applied_turn": self.applied_turn,
        }

cdef class NativeShieldState(_NativeEffect):
    cdef public long long amount
    cdef public object source_id
    cdef public object instance_id

    def __init__(self, amount, source_id, instance_id):
        self.amount = amount
        self.source_id = source_id
        self.instance_id = instance_id

    def record(self):
        return {
            "amount": self.amount,
            "source_id": self.source_id,
            "instance_id": self.instance_id,
        }

cdef class NativeTauntState(_NativeEffect):
    cdef public object source_id
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id

    def __init__(self, source_id, percent, remaining_turns, instance_id):
        self.source_id = source_id
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id

    def record(self):
        return {
            "source_id": self.source_id,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
        }

cdef class NativeReflectState(_NativeEffect):
    cdef public object source_id
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public long long applied_turn

    def __init__(self, source_id, percent, remaining_turns, instance_id, applied_turn):
        self.source_id = source_id
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "source_id": self.source_id,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "applied_turn": self.applied_turn,
        }


_NATIVE_EFFECTS = {
    "ExposedStackState": (NativeExposedStackState, ('remaining_turns', 'mark_instance_id', 'vulnerability_instance_id'), ('remaining_turns',)),
    "VulnerabilityState": (NativeVulnerabilityState, ('percent', 'remaining_turns', 'instance_id', 'source_id'), ('percent', 'remaining_turns')),
    "ShredState": (NativeShredState, ('kind', 'percent', 'remaining_turns', 'instance_id', 'source_id', 'stack_group'), ('percent', 'remaining_turns')),
    "TimedAttackBoostState": (NativeTimedAttackBoostState, ('percent', 'remaining_turns', 'instance_id', 'source_id', 'applied_turn'), ('percent', 'remaining_turns', 'applied_turn')),
    "TimedCriticalBoostState": (NativeTimedCriticalBoostState, ('remaining_turns', 'instance_id', 'applied_turn'), ('remaining_turns', 'applied_turn')),
    "ShieldState": (NativeShieldState, ('amount', 'source_id', 'instance_id'), ('amount',)),
    "TauntState": (NativeTauntState, ('source_id', 'percent', 'remaining_turns', 'instance_id'), ('percent', 'remaining_turns')),
    "ReflectState": (NativeReflectState, ('source_id', 'percent', 'remaining_turns', 'instance_id', 'applied_turn'), ('percent', 'remaining_turns', 'applied_turn')),
}


def _new_effect(name, *args, **kwargs):
    """Use native fields for ordinary effects and preserve unusual values."""
    cls, fields, integers = _NATIVE_EFFECTS[name]
    for field in integers:
        index = fields.index(field)
        value = args[index] if index < len(args) else kwargs.get(field)
        if type(value) is not int or not -1152921504606846976 <= value <= 1152921504606846976:
            return getattr(engine, name)(*args, **kwargs)
    return cls(*args, **kwargs)


cdef class FastUnitState:
    cdef public object spec
    cdef long long _hp_native, _energy_native
    cdef bint _hp_is_native, _energy_is_native
    cdef object _hp_other, _energy_other
    cdef long long _progress_n, _progress_d
    cdef bint _progress_native
    cdef object _progress_other, _progress_cache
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

    cdef inline object _get_progress(self):
        if not self._progress_native:
            return self._progress_other
        if self._progress_cache is None:
            self._progress_cache = Fraction(self._progress_n, self._progress_d)
        return self._progress_cache

    cdef inline bint _progress_ready(self) except *:
        if self._progress_native:
            return self._progress_n >= self._progress_d
        return self._progress_other >= 1

    cdef inline void _set_progress_ratio(self, long long n, long long d) noexcept:
        self._progress_n = n
        self._progress_d = d
        self._progress_native = True
        self._progress_other = None
        self._progress_cache = None

    @property
    def action_progress(self):
        return self._get_progress()

    @action_progress.setter
    def action_progress(self, value):
        if (type(value) is Fraction and abs(value.numerator) <= _RATIO_LIMIT
                and value.denominator <= _RATIO_LIMIT):
            self._progress_n = value.numerator
            self._progress_d = value.denominator
            self._progress_native = True
            self._progress_other = None
            self._progress_cache = value
        else:
            self._progress_other = value
            self._progress_native = False
            self._progress_cache = None

    cdef inline object _get_hp(self):
        if self._hp_is_native:
            return self._hp_native
        return self._hp_other

    cdef inline object _get_energy(self):
        if self._energy_is_native:
            return self._energy_native
        return self._energy_other

    @property
    def current_hp(self):
        return self._get_hp()

    @current_hp.setter
    def current_hp(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._hp_native = value
            self._hp_is_native = True
            self._hp_other = None
        else:
            self._hp_other = value
            self._hp_is_native = False

    @property
    def energy(self):
        return self._get_energy()

    @energy.setter
    def energy(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._energy_native = value
            self._energy_is_native = True
            self._energy_other = None
        else:
            self._energy_other = value
            self._energy_is_native = False

    def __init__(self, spec, current_hp, energy, *, follow_up_charges=0,
                 cosmic_veil_stacks=0, speed_boost_percent=0, fortified_percent=0):
        global engine, rune_module, enemy_module
        if engine is None:
            import two_tone
            import rune_combat
            engine = two_tone
            rune_module = rune_combat
        if enemy_module is None:
            import enemy_controller
            enemy_module = enemy_controller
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


cdef object _critical_damage_typed(object battle, FastUnitState actor, object amount):
    """Resolve a hit's critical roll without re-entering each combat hook."""
    cdef object chance, bonus, source, strength, multiplier
    cdef bint critical
    if amount <= 0:
        return amount, False
    chance = actor.effective_critical_chance
    if actor.spec.side == "ally" and battle._shadow_cast_sources:
        bonus = engine.CHARACTER_TUNING["shade"]["proc_boost"] * sum(
            source.alive for source in battle._shadow_cast_sources)
        if bonus:
            chance = engine._scaled_percent(chance, 100 + bonus)
    critical = chance >= 100 or (chance > 0 and battle.critical_rng.randint(1, 400) <= round(chance * 4))
    if not critical:
        return amount, False
    strength = actor.spec.sharpness_strength
    if strength not in (50, 100) or "rune.sharpness" in actor.spec.disabled_mechanics:
        multiplier = engine._critical_multiplier_for(0, 0)
    else:
        multiplier = engine._critical_multiplier_for(strength, engine.RUNE_TUNING["sharpness"]["critical_damage"])
    return engine.round_ratio(amount * multiplier.numerator, multiplier.denominator), True


cdef bint _standard_battle(object battle):
    return type(battle) is engine.Battle or type(battle) is enemy_module.Phase1Battle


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


def absorb_shields_fast(battle, target, damage, caused_by):
    if not isinstance(target, FastUnitState):
        return NotImplemented
    return _absorb_shields_fast(battle, <FastUnitState>target, damage, caused_by)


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
        if victim._get_hp() * 100 <= victim.spec.stats.hp * threshold:
            before = victim._get_hp()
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
    cdef long long damage_native, applied_native
    cdef bint critical, knocked_out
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
    if _standard_battle(battle):
        final_damage, critical = _critical_damage_typed(battle, actor, before_critical)
    else:
        final_damage, critical = battle._critical_damage(actor.spec.unit_id, before_critical)
    remaining_damage = _absorb_shields_fast(battle, target, final_damage, action_id)
    if (target._hp_is_native and type(remaining_damage) is int
            and 0 <= remaining_damage <= 1152921504606846976):
        damage_native = remaining_damage
        applied_native = min(target._hp_native, damage_native)
        target._hp_native -= applied_native
        applied = applied_native
        knocked_out = target._hp_native == 0
    else:
        applied = min(target.current_hp, remaining_damage)
        target.current_hp = target.current_hp - applied
        knocked_out = target.current_hp == 0
    if knocked_out:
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
            target.exposed_stacks.append(_new_effect("ExposedStackState",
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
    before = typed_unit._get_hp()
    drained = min(max(0, before - 1), engine.round_ratio(before * tuning["drain"], 100))
    typed_unit.current_hp -= drained
    event = battle._emit("health.drain", "angel.monsoon_spring", typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                       ["domain.health", "effect.drain", "effect.toll"],
                       amount={"applied": drained, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before, "after": typed_unit._get_hp()})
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
    before = typed_unit._get_hp()
    typed_unit.current_hp -= cost
    drain = battle._emit("health.drain", "logan.blood_shield", typed_unit.spec.unit_id,
                       typed_unit.spec.unit_id, ["domain.health", "effect.toll", "effect.drain"],
                       amount={"percent": 20, "maximum_hp": typed_unit.spec.stats.hp,
                               "paid": cost, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before,
                                     "after": typed_unit._get_hp()}, caused_by=[activation])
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
    if typed_unit._get_energy() < typed_unit.spec.ultimate_cost:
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
    elif typed_unit.spec.character == "soul" and typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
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
    before = typed_unit._get_hp()
    applied = min(requested, max(0, typed_unit.spec.stats.hp - before))
    typed_unit.current_hp += applied
    battle._emit("health.heal", "logan.blood_pact", sources[0], typed_unit.spec.unit_id,
               ["domain.health", "effect.siphon", "effect.heal", "metric.hp_restored"],
               amount={"source_hp_lost": hp_lost, "percent": percent,
                       "source_ids": sources, "requested": requested,
                       "applied": applied, "unapplied": requested - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()}, caused_by=[cause])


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
    before = typed_unit._get_hp()
    remaining = _absorb_shields_fast(battle, typed_unit, final, (caused_by or ["system"])[0])
    applied = min(before, remaining)
    typed_unit.current_hp -= applied
    if not typed_unit._get_hp():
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
               state_change={"field": "current_hp", "before": before, "after": typed_unit._get_hp()},
               caused_by=caused_by, damage_type="true",
               target_shape="aoe" if distributed else None,
               damage_distribution="distributed" if distributed else None)
    if not typed_unit._get_hp():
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
    typed_unit.timed_critical_boosts.append(_new_effect("TimedCriticalBoostState", turns, instance, battle.turn_counter))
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


def apply_stun_fast(battle, target_id, turns, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    source = battle.units.get(source_id)
    if source and "status.stun" in source.spec.disabled_mechanics:
        return
    if turns <= 0:
        raise ValueError("Stun duration must be a positive whole number")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Stun requires a living target")
    if typed_unit.stunned_turns:
        raise ValueError("Refreshing or stacking an existing Stun is not standardized yet")
    typed_unit.stunned_turns = turns
    instance_id = battle._emit("status.applied", "status.stun", source_id, target_id,
               ["domain.status", "effect.debuff", "effect.control", "target.ally" if typed_unit.spec.side == "ally" else "target.enemy"],
               amount={"duration": turns, "unit": "target_turns"},
               state_change={"field": "stunned_turns", "before": 0, "after": turns},
               duration={"value": turns, "unit": "target_turns",
                         "tick_at": "turn_start", "remaining": turns}, caused_by=caused_by)
    typed_unit.stun_instance_id = instance_id


def grant_shield_fast(battle, target_id, amount, source_id, *, caused_by=None, mechanic_id='logan.blood_shield'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    if amount < 0:
        raise ValueError("Shield cannot be negative")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Shield requires a living target")
    if not amount:
        return 0
    before = sum(s.amount for s in typed_unit.shields)
    instance = battle._emit(
        "shield.granted", mechanic_id, source_id, target_id,
        ["domain.health", "effect.shield"],
        amount={"granted": amount, "unit": "HP"},
        state_change={"field": "shield", "before": before, "after": before + amount},
        caused_by=caused_by, duration={"unit": "until_depleted"})
    typed_unit.shields.append(_new_effect("ShieldState", amount, source_id, instance))
    return amount


def apply_reflect_fast(battle, target_id, percent, turns, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Grant a timed Reflect source. Each source is tracked independently."""
    percent = engine.round_percent(percent)
    if percent <= 0 or type(turns) is not int or turns <= 0:
        raise ValueError("Reflect percentage and duration must be positive")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Reflect requires a living target")
    if source_id not in battle.units:
        raise ValueError("Reflect requires a valid source")
    instance = battle._emit(
        "status.applied", "status.reflect", source_id, target_id,
        ["domain.status", "effect.buff", "effect.reflect"],
        amount={"reflect_percent": percent}, caused_by=caused_by,
        duration={"value": turns, "unit": "target_turns",
                  "tick_at": "turn_end", "remaining": turns})
    typed_unit.reflect_effects.append(_new_effect("ReflectState",
        source_id, percent, turns, instance, battle.turn_counter))
    return instance


def resolve_taunt_fast(battle, actor_id, normal_target, shape='single'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[actor_id]
    """Override a primary target in application order; AoE has no primary."""
    typed_unit = battle.units[actor_id]
    battle._taunt_redirects.pop(actor_id, None)
    if shape == "aoe":
        return normal_target
    rng = getattr(battle, "rng", battle.target_random)
    for taunt in list(typed_unit.taunts):
        source = battle.units.get(taunt.source_id)
        if source is not None and source.downed:
            continue
        if source is None or source.removed:
            typed_unit.taunts.remove(taunt)
            battle._emit("status.expired", "status.taunt", taunt.source_id, actor_id,
                       ["domain.status", "effect.debuff", "effect.taunt"],
                       amount={"reason": "source_unavailable"},
                       effect_instance_id=taunt.instance_id)
            continue
        chance = battle._proc_chance(source, taunt.percent)
        roll, success = engine.roll_percent(rng, chance)
        battle._emit("chance.rolled", "status.taunt", taunt.source_id, actor_id,
                   ["domain.random", "domain.targeting", "effect.taunt"],
                   amount={"roll": roll, "chance_percent": chance,
                           "success": success},
                   effect_instance_id=taunt.instance_id)
        if success:
            if normal_target is not None and normal_target != taunt.source_id:
                battle._taunt_redirects[actor_id] = {
                    "source_id": taunt.source_id, "normal_target": normal_target}
            return taunt.source_id
    return normal_target


def apply_vulnerability_fast(battle, target_id, percent, turns, source_id, *, caused_by=None, mechanic_id='status.vulnerability'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Add a timed Vulnerability source; percentages stack additively."""
    percent = engine.round_percent(percent)
    if percent <= 0 or turns <= 0:
        raise ValueError("Vulnerability percent and duration must be positive whole numbers")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Vulnerability requires a living target")
    before = typed_unit.vulnerability_percent
    instance_id = f"evt_{battle.sequence + 1:05d}"
    instance_id = battle._emit(
        "status.applied", mechanic_id, source_id, target_id,
        ["domain.status", "effect.debuff",
         "target.ally" if typed_unit.spec.side == "ally" else "target.enemy"],
        amount={"vulnerability_percent": percent,
                "unit": "percentage_points"},
        state_change={"field": "vulnerability_percent", "before": before,
                      "after": before + percent},
        caused_by=caused_by,
        duration={"value": turns, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": turns},
        effect_instance_id=instance_id)
    typed_unit.vulnerability_effects.append(_new_effect("VulnerabilityState",
        percent=percent, remaining_turns=turns, instance_id=instance_id,
        source_id=source_id))
    return instance_id


def apply_shred_fast(battle, target_id, percent, turns, source_id, *, kind='both', mechanic_id='status.shred', caused_by=None, stack_group=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Apply a timed Defense reduction. Each source is tracked independently."""
    if kind not in {"both", "physical", "magical"}:
        raise ValueError("Shred kind must be both, physical, or magical")
    percent = engine.round_percent(percent)
    if type(turns) is not int or percent <= 0 or turns <= 0:
        raise ValueError("Shred percent and duration must be positive")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Shred requires a living target")
    before = typed_unit.effective_defenses
    instance_id = f"evt_{battle.sequence + 1:05d}"
    typed_unit.shred_effects.append(_new_effect("ShredState", kind, percent, turns, instance_id, source_id, stack_group))
    after = typed_unit.effective_defenses
    tags = ["domain.status", "effect.debuff", "effect.shred"]
    if kind in {"both", "physical"}:
        tags.append("effect.physical_shred")
    if kind in {"both", "magical"}:
        tags.append("effect.magical_shred")
    battle._emit("status.applied", mechanic_id, source_id, target_id, tags,
               amount={"shred_kind": kind, "shred_percent": percent},
               state_change={"field": "defenses", "before": list(before), "after": list(after)},
               duration={"value": turns, "unit": "target_turns",
                         "tick_at": "turn_start", "remaining": turns},
               caused_by=caused_by, effect_instance_id=instance_id)
    return instance_id


def apply_attack_boost_fast(battle, target_id, percent, source_id, *, maximum_stacks=5):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    percent = engine.round_percent(percent)
    typed_unit = battle.units[target_id]
    if percent <= 0 or maximum_stacks < 1 or not typed_unit.alive:
        raise ValueError("Attack Boost requires a living target and positive values")
    before = typed_unit.attack_boost_percent
    typed_unit.attack_boost_percent = min(percent * maximum_stacks, before + percent)
    battle._emit("status.applied", "status.attack_boost", source_id, target_id,
               ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"percent": percent, "total_percent": typed_unit.attack_boost_percent,
                       "permanent": True, "maximum_stacks": maximum_stacks},
               state_change={"field": "attack_boost_percent", "before": before,
                             "after": typed_unit.attack_boost_percent})


def apply_bleed_fast(battle, target_id, source_id, *, maximum_stacks=10):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    typed_unit = battle.units[target_id]
    if maximum_stacks < 1:
        raise ValueError("Bleed stack cap must be positive")
    if not typed_unit.alive or len(typed_unit.bleed_stacks) >= maximum_stacks:
        return False
    before = len(typed_unit.bleed_stacks)
    instance = battle._emit("status.applied", "status.bleed", source_id, target_id,
                          ["domain.status", "effect.dot"],
                          amount={"percent": 2, "stacks": before + 1},
                          state_change={"field": "bleed_stacks", "before": before, "after": before + 1})
    typed_unit.bleed_stacks.append({"source_id": source_id, "instance_id": instance})
    return True


def apply_echo_fast(battle, source_id, damage_event_ids, percent):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[source_id]
    """Echo one completed attack's actual HP loss to all living opponents."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Percentage must be nonnegative")
    typed_unit = battle.units[source_id]
    if not damage_event_ids or len(set(damage_event_ids)) != len(damage_event_ids):
        raise ValueError("Echo requires unique damage events from one attack")
    def event_by_id(uid):
        try:
            index = int(uid.removeprefix("evt_")) - 1
            event = battle.events[index] if 0 <= index < len(battle.events) else None
            return event if event and event["event_id"] == uid else None
        except (ValueError, TypeError, AttributeError):
            return None

    hits = [event_by_id(uid) for uid in damage_event_ids]
    opposing_side = "enemy" if typed_unit.spec.side == "ally" else "ally"
    if any(hit is None or hit["event_type"] != "health.damage"
           or hit["target_id"] not in battle.units
           or battle.units[hit["target_id"]].spec.side != opposing_side
           or "trigger.reaction" in hit["tags"]
           or not hit["caused_by"] for hit in hits):
        raise ValueError("Echo requires original attack damage against opponents")
    if len({hit["caused_by"][0] for hit in hits}) != 1:
        raise ValueError("Echo damage events must belong to one attack")
    action = event_by_id(hits[0]["caused_by"][0])
    if action is None or action["event_type"] != "action.resolved":
        raise ValueError("Echo requires damage from a resolved attack")
    action_id = action["event_id"]
    action_index = int(action_id.removeprefix("evt_")) - 1
    all_hits = {event["event_id"] for event in battle.events[action_index + 1:]
                if event["event_type"] == "health.damage"
                and event["caused_by"] == [action_id]
                and event["target_id"] in battle.units
                and battle.units[event["target_id"]].spec.side == opposing_side
                and "trigger.reaction" not in event["tags"]}
    if set(damage_event_ids) != all_hits:
        raise ValueError("Echo requires all opposing targets from the attack")
    total_lost = sum(hit["amount"]["applied"] for hit in hits)
    total_echo = engine.round_ratio(total_lost * percent, 100)
    recipients = [battle.units[uid] for uid in battle._living_ids(opposing_side)]
    if not recipients or total_echo == 0:
        return
    echo_id = battle._emit(
        "action.resolved", "mechanic.echo", source_id, None,
        ["trigger.reaction", "damage.true", "target.aoe", "distribution.distributed"],
        amount={"outcome": "triggered", "echo_percent": percent,
                "source_hp_lost": total_lost, "echo_pool": total_echo},
        caused_by=damage_event_ids, damage_type="true", target_shape="aoe",
        damage_distribution="distributed")
    base, remainder = divmod(total_echo, len(recipients))
    echo_lost = 0
    for index, target in enumerate(recipients):
        share = base + (index < remainder)
        echo_lost += battle._fixed_hp_damage(
            target, share, source_id, "mechanic.echo", caused_by=[echo_id],
            distributed=True,
            amount_extra={"echo_percent": percent, "source_hp_lost": total_lost,
                          "echo_pool": total_echo})
    battle._siphon(typed_unit, echo_lost, echo_id)


def apply_recoil_fast(battle, target_id, percent, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Recoil percentage cannot be negative")
    typed_unit = battle.units[target_id]
    amount = engine.round_ratio(typed_unit.spec.stats.hp * percent, 100)
    return battle._fixed_hp_damage(typed_unit, amount, source_id, "toll.recoil", caused_by=caused_by)


def apply_slow_fast(battle, target_id, percent, turns, source_id, mechanic_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Slow sources add together and refresh independently on reapplication."""
    percent = engine.round_percent(percent)
    if percent < 0 or turns < 1:
        raise ValueError("Slow requires a nonnegative percentage and positive duration")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        return
    typed_unit.slows = [e for e in typed_unit.slows
                    if (e["source_id"], e["mechanic_id"]) != (source_id, mechanic_id)]
    typed_unit.slows.append({"source_id": source_id, "mechanic_id": mechanic_id,
                         "percent": percent, "remaining_turns": turns})
    battle._emit("status.applied", mechanic_id, source_id, target_id,
               ["domain.status", "effect.debuff", "effect.slow"],
               amount={"percent": percent}, duration={"value": turns, "unit": "target_turns",
                                                      "remaining": turns}, caused_by=caused_by)


def heal_flat_fast(battle, target_id, amount, source_id, mechanic_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    if amount < 0:
        raise ValueError("Healing cannot be negative")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        return 0
    before = typed_unit._get_hp()
    applied = min(amount, max(0, typed_unit.spec.stats.hp - before))
    typed_unit.current_hp += applied
    battle._emit("health.heal", mechanic_id, source_id, target_id,
               ["domain.health", "effect.heal", "metric.hp_restored"],
               amount={"requested": amount, "applied": applied,
                       "unapplied": amount - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()}, caused_by=caused_by)
    return applied


def heal_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Heal a living unit by a percent of max HP, capped at max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Heal percentage cannot be negative")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Downed or removed units cannot be healed")
    requested = engine.round_ratio(typed_unit.spec.stats.hp * percent, 100)
    before = typed_unit._get_hp()
    applied = min(requested, max(0, typed_unit.spec.stats.hp - before))
    typed_unit.current_hp += applied
    battle._emit("health.heal", source_id, source_id, target_id,
               ["domain.health", "effect.heal", "metric.hp_restored"],
               amount={"requested": requested, "applied": applied,
                       "unapplied": requested - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()})
    return applied


def overheal_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Fill missing HP, then add any surplus above max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Overheal percentage cannot be negative")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Downed or removed units cannot be Overhealed")
    maximum = typed_unit.spec.stats.hp
    if typed_unit._get_hp() > maximum:
        raise ValueError("Overheal can only be applied at or below maximum HP")
    requested = engine.round_ratio(maximum * percent, 100)
    before = typed_unit._get_hp()
    hp_filled = min(requested, maximum - before)
    overheal_added = requested - hp_filled
    typed_unit.current_hp += requested
    battle._emit("health.overheal", source_id, source_id, target_id,
               ["domain.health", "effect.overheal", "metric.hp_restored",
                "metric.overheal_added"],
               amount={"requested": requested, "hp_filled": hp_filled,
                       "overheal_added": overheal_added, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()})
    return hp_filled, overheal_added


def revive_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Revive a downed ally at a percent of max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Revive percentage cannot be negative")
    typed_unit = battle.units[target_id]
    if typed_unit.spec.side != "ally" or not typed_unit.downed:
        raise ValueError("Only a downed ally can be revived")
    restored = engine.round_ratio(typed_unit.spec.stats.hp * percent, 100)
    if restored <= 0:
        raise ValueError("Revive must restore at least 1 HP")
    before = typed_unit._get_hp()
    typed_unit.current_hp = restored
    typed_unit.downed = False
    action_id = battle._emit("health.revive_restore", source_id, source_id, target_id,
                           ["domain.health", "effect.revival", "metric.hp_restored"],
                           amount={"requested": restored,
                                   "overheal_added": max(0, restored - typed_unit.spec.stats.hp),
                                   "unit": "HP"},
                           state_change={"field": "current_hp", "before": before,
                                         "after": typed_unit._get_hp()})
    battle._emit("unit.revived", source_id, source_id, target_id,
               ["domain.health", "effect.revival", "metric.units_revived"],
               caused_by=[action_id])
    return restored


def vitality_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Increase max HP while preserving the current-to-max HP ratio."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Vitality percentage cannot be negative")
    typed_unit = battle.units[target_id]
    if typed_unit.removed:
        raise ValueError("Removed enemies cannot receive Vitality")
    old_max = typed_unit.spec.stats.hp
    new_max = engine.round_ratio(old_max * (100 + percent), 100)
    return battle._set_max_hp(typed_unit, new_max, source_id, percent)


def set_max_hp_fast(battle, target, new_max, source_id, percent):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>target
    old_max = typed_unit.spec.stats.hp
    target_id = typed_unit.spec.unit_id
    if new_max <= old_max:
        if new_max == old_max:
            return old_max, typed_unit._get_hp()
    before_current = typed_unit._get_hp()
    new_current = (0 if typed_unit.downed else
                   engine.round_ratio(before_current * new_max, old_max))
    typed_unit.spec = engine.replace(typed_unit.spec, stats=engine.replace(typed_unit.spec.stats, hp=new_max))
    typed_unit.current_hp = new_current
    event_id = battle._emit("health.max_changed", source_id, source_id, target_id,
                          ["domain.health", "effect.vitality"],
                          amount={"percent": percent, "unit": "HP"},
                          state_change={"field": "max_hp", "before": old_max,
                                        "after": new_max})
    battle._emit("health.current_changed", source_id, source_id, target_id,
               ["domain.health", "effect.vitality"],
               amount={"reason": "preserve_hp_ratio", "unit": "HP"},
               state_change={"field": "current_hp", "before": before_current,
                             "after": new_current}, caused_by=[event_id])
    return new_max, new_current


def tsunade_roll_fast(battle, actor, mechanic, chance, target_id=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    chance = battle._proc_chance(typed_unit, chance)
    roll, success = engine.roll_percent(battle.mechanic_rng, chance)
    event = battle._emit("chance.rolled", mechanic, typed_unit.spec.unit_id, target_id,
                       ["domain.random"], amount={"chance_percent": chance,
                       "roll": roll, "success": success})
    return success, event


def tsunade_boost_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    if len(typed_unit.timed_attack_boosts) >= 2:
        for boost in typed_unit.timed_attack_boosts:
            before = boost.remaining_turns
            boost.remaining_turns = 2
            boost.applied_turn = battle.turn_counter if battle.active_actor_id == typed_unit.spec.unit_id else -1
            battle._emit("status.refreshed", "tsunade.thrash.attack_boost",
                       typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                       ["domain.status", "effect.buff", "effect.attack_boost"],
                       amount={"percent": engine.CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2},
                       state_change={"field": "attack_boost_duration", "before": before, "after": 2},
                       duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
                       caused_by=[cause], effect_instance_id=boost.instance_id)
        return
    instance = f"evt_{battle.sequence + 1:05d}"
    before = typed_unit.effective_attack
    typed_unit.timed_attack_boosts.append(_new_effect("TimedAttackBoostState",
        engine.CHARACTER_TUNING["tsunade"]["attack_boost"], 2, instance, typed_unit.spec.unit_id,
        battle.turn_counter if battle.active_actor_id == typed_unit.spec.unit_id else -1))
    battle._emit("status.applied", "tsunade.thrash.attack_boost", typed_unit.spec.unit_id,
               typed_unit.spec.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"percent": engine.CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2}, state_change={"field": "effective_attack",
               "before": before, "after": typed_unit.effective_attack},
               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end",
                         "remaining": 2}, caused_by=[cause], effect_instance_id=instance)


def apply_basic_amplification_fast(battle, target_id, percent, source_id, *, mechanic_id='effect.amplification', caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    """Add a source of Amplification to the target's next Basic Attack."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Percentage must be nonnegative")
    typed_unit = battle.units[target_id]
    if not typed_unit.alive:
        raise ValueError("Amplification requires a living target")
    before = typed_unit.next_basic_amplification_percent
    typed_unit.next_basic_amplification_percent += percent
    effect_id = battle._emit(
        "status.applied", mechanic_id, source_id, target_id,
        ["domain.status", "effect.buff", "effect.amplification"],
        amount={"amplification_percent": percent, "uses": 1},
        state_change={"field": "next_basic_amplification_percent", "before": before,
                      "after": typed_unit.next_basic_amplification_percent},
        caused_by=caused_by)
    typed_unit.basic_amplification_sources.append(
        {"source_id": source_id, "percent": percent, "instance_id": effect_id})


def remove_source_taunts_fast(battle, source):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>source
    if typed_unit.removed:
        battle._transfer_radiant_glow(typed_unit)
    if typed_unit.prismatic_field_turns:
        typed_unit.prismatic_field_turns = 0
        for uid in battle.formation[typed_unit.spec.side]:
            battle.units[uid].field_attack_bonuses.pop(typed_unit.spec.unit_id, None)
        battle._emit("status.expired", "aurora.prismatic_field", typed_unit.spec.unit_id,
                   typed_unit.spec.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
                   amount={"reason": "source_unavailable"})
    for unit in battle.units.values():
        for taunt in list(unit.taunts):
            if taunt.source_id == typed_unit.spec.unit_id:
                unit.taunts.remove(taunt)
                battle._emit("status.expired", "status.taunt", taunt.source_id,
                           unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                           amount={"reason": "source_unavailable"},
                           effect_instance_id=taunt.instance_id)


def change_energy_fast(battle, unit, delta, mechanic_id, actor_id=None, caused_by=None):
    cdef long long old_energy, change, cost, new_energy
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>unit
    # Outcome-only battles omit resource payloads. Keep the common integer
    # path in C arithmetic and retain the reference path for unusual values.
    if (battle.minimal_events and battle.compact_events
            and type(delta) is int and typed_unit._energy_is_native
            and type(typed_unit.spec.ultimate_cost) is int
            and abs(delta) <= 1152921504606846976
            and abs(typed_unit.spec.ultimate_cost) <= 1152921504606846976):
        old_energy = typed_unit._energy_native
        change = delta
        cost = typed_unit.spec.ultimate_cost
        new_energy = old_energy + change
        if new_energy < 0:
            new_energy = 0
        if new_energy > cost:
            new_energy = cost
        typed_unit._energy_native = new_energy
        if typed_unit.spec.side == "ally" and (old_energy >= cost) != (new_energy >= cost):
            if new_energy >= cost:
                battle._energy_ready_allies.add(typed_unit.spec.unit_id)
            else:
                battle._energy_ready_allies.discard(typed_unit.spec.unit_id)
        battle._omit_event()
        return
    before = typed_unit._get_energy()
    typed_unit.energy = min(typed_unit.spec.ultimate_cost, max(0, typed_unit.energy + delta))
    if (battle.minimal_events and typed_unit.spec.side == "ally"
            and (before >= typed_unit.spec.ultimate_cost) != (typed_unit._get_energy() >= typed_unit.spec.ultimate_cost)):
        if typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
            battle._energy_ready_allies.add(typed_unit.spec.unit_id)
        else:
            battle._energy_ready_allies.discard(typed_unit.spec.unit_id)
    if battle.minimal_events and battle.compact_events:
        battle._omit_event()
        return
    battle._emit("resource.changed", mechanic_id, actor_id or typed_unit.spec.unit_id,
               typed_unit.spec.unit_id, ["domain.resource"],
               amount={"resource": "ultimate_energy", "requested_delta": delta,
                       "applied_delta": typed_unit._get_energy() - before},
               state_change={"field": "energy", "before": before, "after": typed_unit._get_energy()},
               caused_by=caused_by)


def start_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[unit_id]
    typed_unit = battle.units.get(unit_id)
    if not (battle.active_actor_id is None and typed_unit and typed_unit.alive
            and typed_unit.action_progress.numerator >= typed_unit.action_progress.denominator):
        ready = battle.ready_turns()
        if unit_id not in ready:
            raise ValueError(f"{unit_id} is not ready; ready units: {ready}")
    typed_unit = battle.units[unit_id]
    battle.turn_counter += 1
    battle._tick_marks(typed_unit)
    battle._tick_bleed(typed_unit)
    if typed_unit.alive:
        battle._tick_radiant_glow(typed_unit)
    if not typed_unit.alive:
        typed_unit.action_progress -= 1
        battle._emit("turn.ended", "status.bleed", unit_id, unit_id,
                   ["domain.turn_order", "trigger.turn_start"],
                   amount={"skipped": 1, "reason": "defeated_by_dot"})
        return False
    if typed_unit.spec.character == "angel" and "angel.hydration" not in typed_unit.spec.disabled_mechanics:
        tuning = engine.CHARACTER_TUNING["angel"]
        percent = tuning["empowered_hydration"] if typed_unit.empowered_hydration_turns else tuning["hydration"]
        amount = engine.round_ratio(typed_unit.spec.stats.hp * percent, 100)
        battle.heal_flat(unit_id, amount, unit_id, "angel.hydration")
        if typed_unit.empowered_hydration_turns:
            typed_unit.empowered_hydration_turns -= 1
            battle._emit("status.ticked", "angel.hydration.empowered", unit_id, unit_id,
                       ["domain.status", "effect.buff", "trigger.turn_start"],
                       amount={"remaining": typed_unit.empowered_hydration_turns, "unit": "angel_turns"})
            if not typed_unit.empowered_hydration_turns:
                battle._emit("status.expired", "angel.hydration.empowered", unit_id, unit_id,
                           ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
    if typed_unit.stunned_turns:
        before = typed_unit.stunned_turns
        typed_unit.stunned_turns -= 1
        typed_unit.action_progress -= 1
        battle._emit("status.ticked", "status.stun", unit_id, unit_id,
                   ["domain.status", "effect.debuff", "effect.control", "trigger.turn_start"],
                   amount={"remaining": typed_unit.stunned_turns, "unit": "target_turns"},
                   state_change={"field": "stunned_turns", "before": before,
                                 "after": typed_unit.stunned_turns},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": typed_unit.stunned_turns},
                   effect_instance_id=typed_unit.stun_instance_id)
        battle._emit("turn.ended", "status.stun", unit_id, unit_id,
                   ["domain.turn_order", "effect.debuff", "effect.control", "trigger.turn_start"],
                   amount={"skipped": 1, "stun_remaining": typed_unit.stunned_turns},
                   state_change={"field": "action_progress", "before": "1/1",
                                 "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})
        if typed_unit.stunned_turns == 0:
            battle._emit("status.expired", "status.stun", unit_id, unit_id,
                       ["domain.status", "effect.debuff", "effect.control"],
                       amount={"reason": "duration_elapsed"},
                       duration={"value": before, "unit": "target_turns", "remaining": 0},
                       effect_instance_id=typed_unit.stun_instance_id)
            typed_unit.stun_instance_id = None
        battle._end_blood_effects(typed_unit)
        battle._end_slow(typed_unit)
        return False
    battle.active_actor_id = unit_id
    if battle.minimal_events and battle.compact_events:
        turn_started_id = battle._omit_event()
    else:
        turn_started_id = battle._emit(
            "turn.started", "system.turn", unit_id, unit_id,
            ["domain.turn_order", "trigger.turn_start"],
            amount={"action_progress": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})
    if typed_unit.spec.character == "luna" and typed_unit.meteor_shower_charges > 0:
        battle._launch_meteor_shower_attack(
            typed_unit, caused_by=[event_id for event_id in
                             (typed_unit.meteor_shower_instance_id, turn_started_id)
                             if event_id is not None])
    return True


def end_turn_fast(battle):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[battle.active_actor_id]
    if battle.active_actor_id is None:
        raise ValueError("No active turn")
    unit_id = battle.active_actor_id
    typed_unit = battle.units[unit_id]
    before = typed_unit.action_progress
    typed_unit.action_progress -= 1
    battle._end_blood_effects(typed_unit)
    battle._end_slow(typed_unit)
    battle.active_actor_id = None
    if battle.minimal_events and battle.compact_events:
        battle._omit_event()
        return
    battle._emit("turn.ended", "system.turn", unit_id, unit_id,
               ["domain.turn_order", "trigger.turn_end"],
               amount={"progress_spent": "1/1"},
               state_change={"field": "action_progress",
                             "before": f"{before.numerator}/{before.denominator}",
                             "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})


def available_actions_fast(battle, actor_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[actor_id]
    typed_unit = battle.units[actor_id]
    if not typed_unit.alive or typed_unit.stunned_turns:
        return []
    actions: list[dict[str, Any]] = []
    if battle.active_actor_id == actor_id:
        if not (typed_unit.spec.character == "shade" and typed_unit.desolated_prison_turns):
            actions.append({"action": "basic", "targets": battle._living_ids(battle._opposing_side(typed_unit))})
        if typed_unit.spec.character == "shade":
            if typed_unit.desolated_prison_turns or battle.skill_points >= 1:
                actions.append({"action": "eclipse", "skill_point_cost": 0 if typed_unit.desolated_prison_turns else 1})
        elif typed_unit.spec.character == "soul" and battle.skill_points >= 1 and typed_unit.enhance_stacks < 5:
            actions.append({"action": "enhance", "skill_point_cost": 1,
                            "consumes_turn": False})
        elif typed_unit.spec.character == "dawn" and battle.skill_points >= 1:
            targets = [uid for uid in battle._living_ids("ally") if uid != actor_id]
            if targets:
                actions.append({"action": "sponsor", "skill_point_cost": 1, "targets": targets})
        elif typed_unit.spec.character == "dylan" and battle.skill_points >= 1:
            actions.append({"action": "first_strike", "skill_point_cost": 1,
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "luna" and battle.skill_points >= 1:
            actions.append({"action": "exposed", "skill_point_cost": 1,
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "lily" and battle.skill_points >= 1:
            actions.append({"action": "arcane_acid", "skill_point_cost": 1,
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "tsunade" and battle.skill_points >= 1:
            actions.append({"action": "body_slam", "skill_point_cost": 1,
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "logan" and battle.skill_points >= 1 and battle._can_blood_shield(typed_unit):
            actions.append({"action": "blood_shield", "skill_point_cost": 1,
                            "hp_cost": engine.round_ratio(typed_unit.spec.stats.hp, 5)})
        elif typed_unit.spec.character == "aurora" and (typed_unit.cosmic_veil_stacks or battle.skill_points >= 1):
            actions.append({"action": "radiant_glow", "skill_point_cost": 0 if typed_unit.cosmic_veil_stacks else 1,
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "angel" and battle.skill_points >= 1:
            actions.append({"action": "tidal_wave", "skill_point_cost": 1,
                            "mode": typed_unit.tidal_wave_mode + 1,
                            "targets": battle._living_ids("enemy")})
    if typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
        if typed_unit.spec.character == "shade":
            actions.append({"action": "desolated_prison"})
        elif typed_unit.spec.character == "soul":
            actions.append({"action": "lethal_slash", "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "dawn":
            targets = [uid for uid in battle._living_ids("ally") if uid != actor_id]
            if targets:
                actions.append({"action": "investment_ultimate", "targets": targets})
        elif typed_unit.spec.character == "dylan":
            actions.append({"action": "ambush", "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "luna":
            actions.append({"action": "meteor_shower",
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "lily":
            actions.append({"action": "primordial_energy", "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "tsunade":
            actions.append({"action": "thrash", "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "logan":
            actions.append({"action": "blood_thirst",
                            "targets": battle._living_ids("enemy")})
        elif typed_unit.spec.character == "aurora":
            actions.append({"action": "prismatic_field"})
        elif typed_unit.spec.character == "angel":
            actions.append({"action": "monsoon_spring", "targets": [
                uid for uid in battle._living_ids("ally") if uid != actor_id]})
    return actions


def act_fast(battle, actor_id, action, target_id=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[actor_id]
    typed_unit = battle.units[actor_id]
    if action in {"lethal_slash", "investment_ultimate", "ambush", "meteor_shower", "blood_thirst", "thrash", "primordial_energy", "monsoon_spring", "prismatic_field", "desolated_prison"}:
        expected = {"soul": "lethal_slash", "dawn": "investment_ultimate",
                    "dylan": "ambush", "luna": "meteor_shower",
                    "logan": "blood_thirst", "tsunade": "thrash", "lily": "primordial_energy",
                    "angel": "monsoon_spring", "aurora": "prismatic_field",
                    "shade": "desolated_prison"}.get(typed_unit.spec.character)
        if action != expected:
            raise ValueError("Ultimate does not belong to this unit")
        battle._ultimate(typed_unit, target_id)
        return
    if battle.active_actor_id != actor_id:
        raise ValueError("This action requires the actor's active turn")
    if not typed_unit.alive or typed_unit.stunned_turns:
        raise ValueError("A downed or stunned unit cannot act")
    if action == "basic":
        if typed_unit.spec.character == "shade" and typed_unit.desolated_prison_turns:
            raise ValueError("Shade cannot use a regular Basic while Desolated Prison is active")
        if typed_unit.spec.side == "enemy":
            target_id = battle.resolve_taunt(actor_id, target_id)
        battle._basic(typed_unit, target_id)
        battle.end_turn()
    elif action == "eclipse" and typed_unit.spec.character == "shade":
        battle._shade_eclipse(typed_unit)
        battle.end_turn()
    elif action == "enhance" and typed_unit.spec.character == "soul":
        battle._enhance(typed_unit)
    elif action == "sponsor" and typed_unit.spec.character == "dawn":
        if target_id is None:
            raise ValueError("Sponsor requires an ally target")
        battle._sponsor(typed_unit, target_id)
        battle.end_turn()
    elif action == "first_strike" and typed_unit.spec.character == "dylan":
        if target_id is None:
            raise ValueError("First Strike requires an enemy target")
        battle._first_strike(typed_unit, target_id)
        battle.end_turn()
    elif action == "exposed" and typed_unit.spec.character == "luna":
        battle._luna_exposed(typed_unit)
        battle.end_turn()
    elif action == "arcane_acid" and typed_unit.spec.character == "lily":
        battle._arcane_acid(typed_unit)
        battle.end_turn()
    elif action == "body_slam" and typed_unit.spec.character == "tsunade":
        battle._body_slam(typed_unit, target_id)
        battle.end_turn()
    elif action == "blood_shield" and typed_unit.spec.character == "logan":
        battle._blood_shield(typed_unit)
        battle.end_turn()
    elif action == "radiant_glow" and typed_unit.spec.character == "aurora":
        battle._radiant_glow(typed_unit)
        battle.end_turn()
    elif action == "tidal_wave" and typed_unit.spec.character == "angel":
        battle._tidal_wave(typed_unit, target_id)
        battle.end_turn()
    else:
        raise ValueError(f"Unknown or unavailable action: {action}")


def rune_rune_strength_fast(battle, actor, name):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    return typed_unit.spec._rune_strengths.get(name, 0)


def rune_rune_value_fast(battle, actor, name, field):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    strength = battle._rune_strength(typed_unit, name)
    value = rune_module.RUNE_TUNING[name][field]
    return rune_module._scaled_rune_value(value, strength, field in rune_module._PERCENT_FIELDS)


def rune_rune_cooldown_fast(battle, actor, name, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    uid = typed_unit.spec.unit_id
    turns = rune_module.COOLDOWNS[name]
    battle.rune_ready_at[uid][name] = battle.rune_turns[uid] + turns + 1
    battle._emit("resource.changed", f"rune.{name}", uid, uid,
               ["domain.resource", "trigger.reaction"],
               amount={"resource": "rune_cooldown", "set": name,
                       "strength": battle._rune_strength(typed_unit, name),
                       "turns": turns, "ready_at_owner_turn": battle.rune_ready_at[uid][name]},
               caused_by=caused_by)


def rune_start_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[unit_id]
    typed_unit = battle.units.get(unit_id)
    if not (battle.active_actor_id is None and typed_unit and typed_unit.alive
            and typed_unit.action_progress.numerator >= typed_unit.action_progress.denominator):
        if unit_id not in battle.ready_turns():
            return super(engine.RuneCombatMixin, battle).start_turn(unit_id)
    battle.rune_turns[unit_id] += 1
    for name, ready_at in list(battle.rune_ready_at[unit_id].items()):
        if ready_at == battle.rune_turns[unit_id]:
            battle._emit("resource.changed", f"rune.{name}", unit_id, unit_id,
                       ["domain.resource", "trigger.turn_start"],
                       amount={"resource": "rune_cooldown", "set": name,
                               "turns": 0, "ready": True})
    started = super(engine.RuneCombatMixin, battle).start_turn(unit_id)
    if not started:
        battle._expire_dark_matter_immunity(unit_id)
    return started


def rune_end_turn_fast(battle):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[battle.active_actor_id]
    unit_id = battle.active_actor_id
    result = super(engine.RuneCombatMixin, battle).end_turn()
    battle._expire_dark_matter_immunity(unit_id)
    return result


def rune_act_fast(battle, actor_id, action, target_id=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[actor_id]
    first_event = len(battle.events)
    # Standard battles inherit the core action dispatcher unchanged.
    if _standard_battle(battle):
        result = act_fast(battle, actor_id, action, target_id)
    else:
        result = super(engine.RuneCombatMixin, battle).act(actor_id, action, target_id)
    typed_unit = battle.units[actor_id]
    if action not in rune_module.ETERNAL_SUN_ACTIONS or not typed_unit.spec.rune_set_strengths:
        return result
    stacks = battle.amplify_pending.get(actor_id, 0)
    amplify = (typed_unit.alive and battle._rune_ready(typed_unit, "amplify")
               and stacks < rune_module.RUNE_TUNING["amplify"]["max_stacks"])
    eternal_sun = battle._rune_ready(typed_unit, "eternal_sun")
    if not amplify and not eternal_sun:
        return result
    cause = next((e["event_id"] for e in battle.events[first_event:]
                  if e["event_type"] == "action.resolved"
                  and e["actor_id"] == actor_id), None)
    if amplify:
        battle.amplify_pending[actor_id] = stacks + 1
        battle.apply_basic_amplification(actor_id, battle._rune_value(typed_unit, "amplify", "basic_amplification"),
                                       actor_id, mechanic_id="rune.amplify",
                                       caused_by=[cause] if cause else [])
    if eternal_sun:
        causes = [cause] if cause else []
        battle._change_energy(typed_unit, battle._rune_value(typed_unit, "eternal_sun", "energy"),
                            "rune.eternal_sun", caused_by=causes)
        battle._rune_cooldown(typed_unit, "eternal_sun", causes)
    return result


def rune_rune_recycle_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.spec.rune_set_strengths or not battle._rune_ready(typed_unit, "recycle"):
        return
    points = battle._rune_value(typed_unit, "recycle", "skill_points")
    before = battle.skill_points
    battle._change_sp(points, "rune.recycle", typed_unit.spec.unit_id)
    if battle.skill_points > before:
        battle._rune_cooldown(typed_unit, "recycle")


def rune_basic_fast(battle, actor, target_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.spec.rune_set_strengths and not battle.amplify_pending.get(typed_unit.spec.unit_id, 0):
        return super(engine.RuneCombatMixin, battle)._basic(typed_unit, target_id, caused_by=caused_by)
    stacks = battle.amplify_pending.get(typed_unit.spec.unit_id, 0)
    start = len(battle.events)
    result = super(engine.RuneCombatMixin, battle)._basic(typed_unit, target_id, caused_by=caused_by)
    if typed_unit.alive and battle._rune_ready(typed_unit, "thorns"):
        from two_tone import round_ratio
        cause = next((e["event_id"] for e in battle.events[start:]
                      if e["event_type"] == "action.resolved"
                      and e["actor_id"] == typed_unit.spec.unit_id
                      and e["mechanic_id"].endswith(".basic_attack")), None)
        if cause:
            percent = battle._rune_value(typed_unit, "thorns", "shield")
            shield = round_ratio(typed_unit.spec.stats.hp * percent, 100)
            battle.grant_shield(typed_unit.spec.unit_id, shield, typed_unit.spec.unit_id,
                              caused_by=[cause], mechanic_id="rune.thorns")
            battle._rune_cooldown(typed_unit, "thorns", [cause])
    if stacks and any(e["event_type"] == "health.damage"
                      and e["actor_id"] == typed_unit.spec.unit_id
                      and e["mechanic_id"].endswith(".basic_attack")
                      and e["amount"]["applied"] + e["amount"].get("shield_absorbed", 0) > 0
                      for e in battle.events[start:]):
        battle.amplify_pending.pop(typed_unit.spec.unit_id, None)
        battle._rune_cooldown(typed_unit, "amplify")
    elif stacks and typed_unit.alive:
        # Restore the consumed Rune bonus if the Basic dealt no damage.
        battle.apply_basic_amplification(typed_unit.spec.unit_id,
                                       stacks * battle._rune_value(typed_unit, "amplify", "basic_amplification"),
                                       typed_unit.spec.unit_id, mechanic_id="rune.amplify")
    return result


def rune_on_attack_received_fast(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>attacker
    super(engine.RuneCombatMixin, battle)._on_attack_received(typed_unit, defender, damage_event_id, hp_lost, shield_absorbed)
    strength = battle._rune_strength(defender, "thorns")
    if (strength not in (50, 100) or "rune.thorns" in defender.spec.disabled_mechanics
            or shield_absorbed <= 0 or not typed_unit.alive or typed_unit is defender):
        return
    from two_tone import round_ratio
    percent = battle._rune_value(defender, "thorns", "reflect")
    amount = round_ratio(shield_absorbed * percent, 100)
    if not amount:
        return
    reaction = battle._emit(
        "action.resolved", "rune.thorns", defender.spec.unit_id, typed_unit.spec.unit_id,
        ["trigger.reaction", "effect.reflect", "damage.true"],
        amount={"shield_absorbed": shield_absorbed, "reflect_percent": percent,
                "strength": strength, "requested": amount},
        caused_by=[damage_event_id])
    lost = battle._fixed_hp_damage(typed_unit, amount, defender.spec.unit_id, "rune.thorns.reflect",
                                 caused_by=[reaction], reaction=True)
    battle._siphon(defender, lost, reaction)


def rune_enhance_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._enhance(typed_unit)
    battle._rune_recycle(typed_unit)
    return result


def rune_radiant_glow_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._radiant_glow(typed_unit)
    battle._rune_recycle(typed_unit)
    return result


def rune_tidal_wave_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._tidal_wave(typed_unit, target_id)
    battle._rune_recycle(typed_unit)
    return result


def rune_sponsor_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._sponsor(typed_unit, target_id)
    battle._rune_recycle(typed_unit)
    if target_id != typed_unit.spec.unit_id and battle._rune_ready(typed_unit, "unity"):
        percent = battle._rune_value(typed_unit, "unity", "advance")
        events = [battle._rune_progress(typed_unit, battle.units[uid], "unity", percent, 1)
                  for uid in battle._living_ids(typed_unit.spec.side)]
        battle._rune_cooldown(typed_unit, "unity", events)
    return result


def rune_first_strike_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._first_strike(typed_unit, target_id)
    battle._rune_recycle(typed_unit)
    return result


def rune_luna_exposed_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._luna_exposed(typed_unit)
    battle._rune_recycle(typed_unit)
    return result


def rune_arcane_acid_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._arcane_acid(typed_unit)
    battle._rune_recycle(typed_unit)
    return result


def rune_body_slam_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._body_slam(typed_unit, target_id)
    battle._rune_recycle(typed_unit)
    return result


def rune_blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._blood_shield(typed_unit)
    battle._rune_recycle(typed_unit)
    if not battle._rune_ready(typed_unit, "unity"):
        return result
    other_allies = [uid for uid in battle._living_ids(typed_unit.spec.side)
                    if uid != typed_unit.spec.unit_id]
    if other_allies:
        percent = battle._rune_value(typed_unit, "unity", "advance")
        events = [battle._rune_progress(typed_unit, battle.units[uid], "unity", percent, 1)
                  for uid in battle._living_ids(typed_unit.spec.side)]
        battle._rune_cooldown(typed_unit, "unity", events)
    return result


def rune_attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, **kwargs):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    active = (mechanic_id in {"dylan.first_strike", "luna.exposed", "tsunade.body_slam", "lily.arcane_acid", "angel.tidal_wave"}
              and battle._rune_ready(typed_unit, "aftermath"))
    if active:
        kwargs["echo_percent"] = battle._rune_value(typed_unit, "aftermath", "echo")
        kwargs["echo_source_id"] = typed_unit.spec.unit_id
    result = super(engine.RuneCombatMixin, battle)._attack(typed_unit, target_ids, damage_type, multiplier_quarters,
                             mechanic_id=mechanic_id, **kwargs)
    if active:
        battle._rune_cooldown(typed_unit, "aftermath", [result])
    return result


def rune_ultimate_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = super(engine.RuneCombatMixin, battle)._ultimate(typed_unit, target_id)
    if typed_unit.spec.rune_set_strengths and battle._rune_ready(typed_unit, "dark_matter"):
        percent = battle._rune_value(typed_unit, "dark_matter", "delay")
        for uid in battle._living_ids(battle._opposing_side(typed_unit)):
            if uid in battle.dark_matter_immunity:
                continue
            event = battle._rune_progress(typed_unit, battle.units[uid], "dark_matter", percent, -1)
            battle.dark_matter_immunity[uid] = battle.rune_turns[uid]
            battle._emit("status.applied", "rune.dark_matter.immunity",
                       typed_unit.spec.unit_id, uid, ["domain.status", "effect.dark_matter_immunity"],
                       amount={"turns": 1},
                       duration={"value": 1, "unit": "target_turns", "remaining": 1},
                       caused_by=[event])
    return result


def enemy_basic_fast(battle, actor, target_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.character in {"tiger", "unicorn"}:
        targets = battle._enemy_blast_targets(target_id)
        battle._attack(typed_unit, targets, typed_unit.spec.basic_damage_type, 3,
                     mechanic_id=f"{typed_unit.spec.character}.basic_attack",
                     distribution="full", target_shape="blast")
    else:
        super(enemy_module.Phase1Battle, battle)._basic(typed_unit, target_id, caused_by=caused_by)


def enemy_enemy_special_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    kind = typed_unit.spec.character
    target_id = battle.resolve_taunt(typed_unit.spec.unit_id, target_id, "blast")
    targets = battle._enemy_blast_targets(target_id)
    damage_type = "magical" if kind == "unicorn" else "physical"
    start = len(battle.events) if kind == "unicorn" else None
    action = battle._attack(typed_unit, targets, damage_type, 4,
                          mechanic_id=f"{kind}.special_attack",
                          distribution="full", target_shape="blast")
    if kind == "tiger" and typed_unit.alive:
        battle.apply_attack_boost(typed_unit.spec.unit_id, 10, typed_unit.spec.unit_id, maximum_stacks=5)
    elif kind == "unicorn":
        # Heal is based on actual HP removed across all targets.
        damage = sum(e["amount"]["applied"] for e in battle.events[start:]
                     if e["event_type"] == "health.damage" and
                     e["mechanic_id"] == "unicorn.special_attack")
        battle.heal_flat(typed_unit.spec.unit_id, enemy_module.round_value(Fraction(damage * 20, 100)),
                       typed_unit.spec.unit_id, "unicorn.special_attack", caused_by=[action])
    elif kind == "bear":
        for uid in targets:
            battle.apply_bleed(uid, typed_unit.spec.unit_id, maximum_stacks=2)


def enemy_enemy_ultimate_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.character != "bear":
        raise ValueError("Only Bear has a Phase 1 Ultimate")
    targets = battle._living_ids("ally")
    if not targets:
        return
    action = battle._attack(typed_unit, targets, "physical", 7,
                          mechanic_id="bear.ultimate_attack",
                          distribution="full", target_shape="aoe")
    battle.apply_recoil(typed_unit.spec.unit_id, 10, typed_unit.spec.unit_id, caused_by=[action])


def enemy_change_energy_fast(battle, unit, delta, mechanic_id, actor_id=None, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>unit
    if typed_unit.spec.side == "enemy":
        before = typed_unit._get_energy()
        battle._emit("resource.change_suppressed", mechanic_id,
                   actor_id or typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                   ["domain.resource", "target.enemy"],
                   amount={"resource": "ultimate_energy",
                           "requested_delta": delta, "applied_delta": 0,
                           "reason": "enemies_do_not_use_energy"},
                   state_change={"field": "energy", "before": before,
                                 "after": before})
        return
    super(enemy_module.Phase1Battle, battle)._change_energy(typed_unit, delta, mechanic_id, actor_id, caused_by=caused_by)


def enemy_attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, distribution, target_shape=None, trigger_follow_up=True, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    action_id = super(enemy_module.Phase1Battle, battle)._attack(
        typed_unit, target_ids, damage_type, multiplier_quarters,
        mechanic_id=mechanic_id, distribution=distribution,
        target_shape=target_shape, trigger_follow_up=trigger_follow_up,
        caused_by=caused_by)
    if typed_unit.spec.side != "enemy":
        return action_id

    for target_id in target_ids:
        target = battle.units[target_id]
        if typed_unit.spec.character == "monkey":
            roll_event = battle._passive_roll(typed_unit, target, "monkey.banana_peel",
                                            action_id, chance=15)
            roll = battle.events[-1]["amount"]["roll"]
            if roll <= 15:
                if not target.alive:
                    battle._emit(
                        "status.application_skipped", "monkey.banana_peel",
                        typed_unit.spec.unit_id, target_id,
                        ["domain.status", "effect.debuff", "effect.control"],
                        amount={"reason": "target_no_longer_living",
                                "duration": 1, "unit": "target_turns"},
                        caused_by=[roll_event])
                elif target.stunned_turns:
                    battle._emit(
                        "status.application_skipped", "monkey.banana_peel",
                        typed_unit.spec.unit_id, target_id,
                        ["domain.status", "effect.debuff", "effect.control"],
                        amount={"reason": "target_already_stunned",
                                "duration": 1, "unit": "target_turns"},
                        caused_by=[roll_event])
                else:
                    battle._apply_passive_stun(typed_unit, target, roll_event)
        elif typed_unit.spec.character == "goblin" and typed_unit.alive:
            roll_event = battle._passive_roll(typed_unit, target, "goblin.pursuit",
                                            action_id, chance=25)
            roll = battle.events[-1]["amount"]["roll"]
            if roll <= 25:
                before = typed_unit.action_progress
                typed_unit.action_progress += Fraction(1, 2)
                battle._emit(
                    "turn.progress_changed", "goblin.pursuit",
                    typed_unit.spec.unit_id, typed_unit.spec.unit_id,
                    ["domain.turn_order", "effect.buff", "effect.action_advance"],
                    amount={"action_advance_percent": 50,
                            "unit": "turn_progress"},
                    state_change={"field": "action_progress",
                                  "before": battle._fraction_text(before),
                                  "after": battle._fraction_text(typed_unit.action_progress)},
                    caused_by=[roll_event])
        elif typed_unit.spec.character == "slime":
            if target.alive:
                battle.apply_vulnerability(
                    target_id, 20, 2, typed_unit.spec.unit_id,
                    caused_by=[action_id], mechanic_id="slime.residue")
            else:
                battle._emit(
                    "status.application_skipped", "slime.residue",
                    typed_unit.spec.unit_id, target_id,
                    ["domain.status", "effect.debuff"],
                    amount={"reason": "target_no_longer_living",
                            "vulnerability_percent": 20,
                            "duration": 2, "unit": "target_turns"},
                    caused_by=[action_id])
    return action_id


def enemy_passive_roll_fast(battle, actor, target, mechanic_id, caused_by, *, chance):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    roll = battle.rng.randint(1, 100)
    return battle._emit(
        "chance.rolled", mechanic_id, typed_unit.spec.unit_id, target.spec.unit_id,
        ["trigger.passive", "domain.random"],
        amount={"chance_percent": chance, "roll": roll,
                "range": [1, 100], "success": roll <= chance},
        caused_by=[caused_by])


def enemy_apply_passive_stun_fast(battle, actor, target, caused_by):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    before = target.stunned_turns
    target.stunned_turns = 1
    instance_id = battle._emit(
        "status.applied", "monkey.banana_peel", typed_unit.spec.unit_id,
        target.spec.unit_id,
        ["domain.status", "effect.debuff", "effect.control",
         "target.ally" if target.spec.side == "ally" else "target.enemy"],
        amount={"duration": 1, "unit": "target_turns"},
        state_change={"field": "stunned_turns", "before": before, "after": 1},
        caused_by=[caused_by],
        duration={"value": 1, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": 1})
    target.stun_instance_id = instance_id


def enemy_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[unit_id]
    """Resolve one seeded enemy turn using the tier's eligible categories."""
    if battle.outcome is not None:
        return False
    typed_unit = battle.units[unit_id]
    kind = typed_unit.spec.character
    if typed_unit.spec.side != "enemy" or kind not in enemy_module._ENEMY_CATEGORIES:
        raise ValueError("No Phase 1 behavior defined for this unit")
    if not battle.start_turn(unit_id):
        return False
    categories, total = enemy_module._ENEMY_CATEGORIES[kind]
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
        battle.enemy_ultimate(typed_unit)
        battle.end_turn()
        return True
    if kind in {"tiger", "unicorn"} or (kind == "bear" and selected == "special"):
        order = battle.formation["ally"]
        _, centers = enemy_module.blast_target_options(tuple(order), tuple(living))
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
        battle.enemy_special(typed_unit, target_id)
        battle.end_turn()
    return True


def critical_multiplier_fast(battle, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[source_id]
    typed_unit = battle.units.get(source_id)
    strength = typed_unit.spec.sharpness_strength if typed_unit else 0
    if strength not in (50, 100) or "rune.sharpness" in typed_unit.spec.disabled_mechanics:
        return engine._critical_multiplier_for(0, 0)
    return engine._critical_multiplier_for(strength, engine.RUNE_TUNING["sharpness"]["critical_damage"])


def critical_damage_fast(battle, source_id, amount):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[source_id]
    """Roll once for each original damage instance, before Shield absorption."""
    typed_unit = battle.units.get(source_id)
    if typed_unit is None or amount <= 0:
        return amount, False
    chance = battle._critical_chance(typed_unit)
    critical = chance >= 100 or (chance > 0 and battle.critical_rng.randint(1, 400) <= round(chance * 4))
    if not critical:
        return amount, False
    multiplier = battle._critical_multiplier(source_id)
    return engine.round_ratio(amount * multiplier.numerator, multiplier.denominator), True


def shadow_cast_bonus_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit.spec.side != "ally" or not battle._shadow_cast_sources:
        return 0
    return engine.CHARACTER_TUNING["shade"]["proc_boost"] * sum(
        source.alive for source in battle._shadow_cast_sources)


def critical_chance_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    chance = typed_unit.effective_critical_chance
    bonus = battle._shadow_cast_bonus(typed_unit)
    return engine._scaled_percent(chance, 100 + bonus) if bonus else chance


def proc_chance_fast(battle, actor, chance):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    bonus = battle._shadow_cast_bonus(typed_unit)
    return min(100, engine._scaled_percent(chance, 100 + bonus))


def can_blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    return typed_unit.alive and typed_unit._get_hp() > engine.round_ratio(typed_unit.spec.stats.hp, 5)


def soul_basic_targets_fast(battle, primary):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[battle.active_actor_id]
    enemies = battle._living_ids("enemy")
    typed_unit = battle.units[battle.active_actor_id]
    if typed_unit.enhance_stacks >= 5:
        return enemies
    if typed_unit.enhance_stacks >= 3:
        if primary not in enemies:
            raise ValueError("Enhanced Blast Basic Attack requires a primary enemy target")
        order = battle.formation["enemy"]
        index = order.index(primary)
        return [uid for uid in order[max(0, index - 1):index + 2]
                if uid in enemies]
    if primary not in enemies:
        raise ValueError("Basic Attack requires an enemy target")
    return [primary]


def selected_targets_fast(battle, actor, side, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if target_id not in battle._living_ids(side):
        raise ValueError(f"Select a living {side} target")
    return [target_id]


cdef object _policy_single_target(object battle):
    cdef list living = battle._living_ids("enemy")
    cdef list tied
    cdef object uid, extreme, chosen
    cdef int draw
    if not living:
        raise ValueError("There is no living enemy to target")
    draw = battle.target_rng.randint(1, 100)
    if draw <= 50:
        extreme = min((<FastUnitState>battle.units[uid])._get_hp() for uid in living)
        tied = [uid for uid in living if (<FastUnitState>battle.units[uid])._get_hp() == extreme]
    elif draw <= 80:
        extreme = max((<FastUnitState>battle.units[uid])._get_hp() for uid in living)
        tied = [uid for uid in living if (<FastUnitState>battle.units[uid])._get_hp() == extreme]
    else:
        tied = living
    chosen = battle.target_rng.choice(tied)
    # target.selected is omitted in compact battles, but its ID is reserved.
    battle._omit_event()
    return chosen


cdef object _policy_blast_target(object battle):
    cdef list living = battle._living_ids("enemy")
    cdef object centers, chosen
    if not living:
        raise ValueError("There is no living enemy to target")
    _, centers = engine.blast_target_options(tuple(battle.formation["enemy"]), tuple(living))
    chosen = battle.target_rng.choice(list(centers))
    battle._omit_event()
    return chosen


cdef object _policy_highest_attack(object battle, object actor_id):
    cdef list living = [uid for uid in battle._living_ids("ally") if uid != actor_id]
    cdef object highest = max((<FastUnitState>battle.units[uid]).spec.stats.attack for uid in living)
    cdef list tied = [uid for uid in living if (<FastUnitState>battle.units[uid]).spec.stats.attack == highest]
    cdef object chosen = battle.target_rng.choice(tied)
    battle._omit_event()
    return chosen


cdef bint _policy_ultimate(object battle, object uid, object profile, object dawn_policy):
    cdef FastUnitState actor = <FastUnitState>battle.units[uid]
    cdef object action, target = None, candidates
    cdef int roll
    # Keep the action mapping shared with the reference policy.
    from rating_runner import ULTIMATE_ACTIONS
    action = ULTIMATE_ACTIONS.get(actor.spec.character)
    if not actor.alive or actor.stunned_turns or action is None or actor._get_energy() < actor.spec.ultimate_cost:
        return False
    if action == "investment_ultimate" and not any(
            other != uid for other in battle._living_ids(actor.spec.side)):
        return False
    roll = battle.action_rng.randint(1, 100)
    battle._omit_event()
    if roll > profile["ultimate"]:
        return False
    if action == "investment_ultimate":
        if dawn_policy == "lowest_energy":
            candidates = [other for other in battle._living_ids("ally") if other != uid]
            target = min(candidates, key=lambda other: (
                (<FastUnitState>battle.units[other])._get_energy(),
                -(<FastUnitState>battle.units[other]).spec.stats.attack))
        else:
            target = _policy_highest_attack(battle, uid)
    rune_act_fast(battle, uid, action, target_id=target)
    return True


cdef object _policy_action(object battle, object uid, object profile):
    cdef FastUnitState actor = <FastUnitState>battle.units[uid]
    cdef object character = actor.spec.character
    cdef bint can_skill = battle.skill_points > 0
    cdef int basic_weight, skill_weight, draw
    from rating_runner import SKILL_ACTIONS
    can_skill = can_skill and character in SKILL_ACTIONS
    if character == "aurora" and actor.cosmic_veil_stacks:
        can_skill = True
    if character == "shade" and actor.desolated_prison_turns:
        return "skill"
    if character == "logan":
        can_skill = can_skill and battle._can_blood_shield(actor)
    # Profiles supplied by the rating runner contain ordinary positive ints.
    # Keep Python integer arithmetic for user-defined weights.
    if type(profile["basic"]) is not int or type(profile["skill"]) is not int or not (
            0 < profile["basic"] <= 1000000 and 0 < profile["skill"] <= 1000000):
        from rating_runner import _weighted_action
        return _weighted_action(battle, uid, profile)
    basic_weight = profile["basic"]
    skill_weight = profile["skill"] if can_skill else 0
    draw = battle.action_rng.randint(1, basic_weight + skill_weight)
    battle._omit_event()
    return "basic" if draw <= basic_weight else "skill"


cdef int _policy_enhances(object battle, FastUnitState actor) except -1:
    cdef int affordable = min(battle.skill_points, 5 - actor.enhance_stacks)
    cdef int total, draw, boundary = 0, selected = 0
    cdef object count, weight
    from rating_runner import SOUL_ENHANCE_WEIGHTS
    eligible = {count: weight for count, weight in SOUL_ENHANCE_WEIGHTS.items() if count <= affordable}
    if not eligible:
        raise ValueError("Soul needs at least one Skill Point to select Skill")
    total = sum(eligible.values())
    draw = battle.action_rng.randint(1, total)
    selected = next(iter(eligible))
    for count, weight in eligible.items():
        boundary += weight
        if draw <= boundary:
            selected = count
            break
    battle._omit_event()
    return selected


cdef void _policy_ally_turn(object battle, object uid, object profile) except *:
    cdef FastUnitState actor
    cdef object choice, character, target
    cdef int count, i
    if not battle.start_turn(uid):
        return
    if battle.outcome is not None:
        battle.end_turn()
        return
    actor = <FastUnitState>battle.units[uid]
    choice = _policy_action(battle, uid, profile)
    character = actor.spec.character
    if choice == "skill":
        if character == "shade":
            rune_act_fast(battle, uid, "eclipse")
            return
        if character == "aurora":
            rune_act_fast(battle, uid, "radiant_glow")
            return
        if character == "angel":
            target = (_policy_blast_target(battle) if actor.tidal_wave_mode == 1
                      else _policy_single_target(battle) if actor.tidal_wave_mode == 2 else None)
            rune_act_fast(battle, uid, "tidal_wave", target_id=target)
            return
        if character == "soul":
            count = _policy_enhances(battle, actor)
            for i in range(count):
                rune_act_fast(battle, uid, "enhance")
        if character == "dawn" and any(other != uid for other in battle._living_ids("ally")):
            rune_act_fast(battle, uid, "sponsor", target_id=_policy_highest_attack(battle, uid))
            return
        if character == "dylan":
            rune_act_fast(battle, uid, "first_strike", target_id=_policy_single_target(battle))
            return
        if character == "luna":
            rune_act_fast(battle, uid, "exposed")
            return
        if character == "lily":
            rune_act_fast(battle, uid, "arcane_acid")
            return
        if character == "tsunade":
            rune_act_fast(battle, uid, "body_slam", target_id=_policy_blast_target(battle))
            return
        if character == "logan":
            rune_act_fast(battle, uid, "blood_shield")
            return
    if character in {"dylan", "logan"}:
        target = _policy_blast_target(battle)
    elif character in {"soul", "dawn", "tsunade", "angel"}:
        target = _policy_single_target(battle)
    else:
        target = None
    rune_act_fast(battle, uid, "basic", target_id=target)


def run_compact_battle_loop(battle, profile, max_turns, dawn_target_policy):
    """Run the rating policy in Cython for standard compact battles."""
    cdef Py_ssize_t completed = 0, limit
    cdef bint changed
    cdef object ready, uid, other
    cdef FastUnitState actor
    if (not _standard_battle(battle) or not battle._fast_state
            or not battle.minimal_events or not battle.compact_events
            or type(max_turns) is not int or not 0 <= max_turns <= 2147483647
            or any(not isinstance(unit, FastUnitState) for unit in battle.units.values())):
        return NotImplemented
    limit = max_turns
    while battle.outcome is None and completed < limit:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        changed = False
        if battle._energy_ready_allies:
            for other in battle.formation["ally"]:
                if other not in battle._energy_ready_allies:
                    continue
                if _policy_ultimate(battle, other, profile, dawn_target_policy):
                    changed = True
                    if battle.outcome is not None:
                        break
        if battle.outcome is not None:
            break
        if changed:
            ready = [uid for uid, unit in battle.units.items()
                     if (<FastUnitState>unit).alive and (<FastUnitState>unit).action_progress >= 1]
        if not ready:
            continue
        if len(ready) == 1:
            uid = ready[0]
        else:
            uid = battle.tie_rng.choice(ready)
            battle._omit_event()
        actor = <FastUnitState>battle.units[uid]
        if actor.spec.side == "enemy":
            enemy_turn_fast(battle, uid)
        else:
            _policy_ally_turn(battle, uid, profile)
        completed += 1
    return completed


def apply_taunt_fast(battle, target_id, percent, turns, source_id, *, refresh=False, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>battle.units[target_id]
    percent = engine.round_percent(percent)
    target, source = battle.units[target_id], battle.units[source_id]
    if not 0 < percent <= 100 or turns <= 0:
        raise ValueError("Taunt requires a chance from 1 to 100 and positive duration")
    if not target.alive or not source.alive or target.spec.side == source.spec.side:
        raise ValueError("Taunt requires living opponents")
    existing = next((t for t in target.taunts if t.source_id == source_id), None)
    if refresh and existing:
        before = existing.remaining_turns
        existing.remaining_turns = turns
        existing.percent = percent
        battle._emit("status.refreshed", "status.taunt", source_id, target_id,
                   ["domain.status", "effect.debuff", "effect.taunt"],
                   amount={"chance_percent": percent, "remaining": turns},
                   state_change={"field": "taunt_duration", "before": before,
                                 "after": turns}, caused_by=caused_by,
                   effect_instance_id=existing.instance_id,
                   duration={"value": turns, "unit": "target_turns",
                             "remaining": turns})
        return
    instance = battle._emit("status.applied", "status.taunt", source_id, target_id,
                          ["domain.status", "effect.debuff", "effect.taunt"],
                          amount={"chance_percent": percent, "duration": turns,
                                  "refresh_on_reapplication": refresh},
                          caused_by=caused_by,
                          duration={"value": turns, "unit": "target_turns",
                                    "remaining": turns})
    target.taunts.append(_new_effect("TauntState", source_id, percent, turns, instance))
