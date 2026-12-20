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
