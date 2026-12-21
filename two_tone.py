"""Headless Two-Tone battle engine, using only the Python standard library.

The engine exposes legal actions and a structured event log so an external
player (including an AI player) can inspect state and choose actions.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction
from balance_parameters import CHARACTER_STATS, CHARACTER_TUNING, RUNE_TUNING
from functools import cached_property, lru_cache
import random
from typing import Any, Iterable
from rune_combat import RuneCombatMixin

LUNA_EXPOSED_MAX_STACKS = 2
LUNA_EXPOSED_VULNERABILITY_PERCENT = CHARACTER_TUNING["luna"]["exposed_vulnerability"]
LUNA_EXPOSED_DURATION = 2


@lru_cache(maxsize=32768)
def _advance_timeline(cycle_value: int, state: tuple) -> tuple:
    """Reuse exact timeline transitions for identical speed/progress states."""
    # Compare times using integer cross-products, constructing each resulting
    # Fraction only once. All moving units have positive Speed.
    speed, progress = state[0]
    best_num = progress.denominator - progress.numerator
    best_den = progress.denominator * speed
    for speed, progress in state[1:]:
        numerator = progress.denominator - progress.numerator
        denominator = progress.denominator * speed
        if numerator * best_den < best_num * denominator:
            best_num, best_den = numerator, denominator
    elapsed = Fraction(max(0, best_num) * cycle_value, best_den)
    if not elapsed:
        return elapsed, tuple(progress for _, progress in state)
    num, den = elapsed.numerator, elapsed.denominator
    scale = cycle_value * den
    return elapsed, tuple(
        Fraction(progress.numerator * scale + speed * num * progress.denominator,
                 progress.denominator * scale)
        for speed, progress in state)


def shredded_defense(base: int, percent: int) -> int:
    """Resolve an additive Defense reduction into a whole-number stat."""
    return base if percent == 0 else round_ratio(base * (100 - percent), 100)


def penetrated_defenses(base_physical: int, base_magical: int, physical: int,
                        magical: int, physical_percent: int,
                        magical_percent: int) -> tuple[int, int]:
    """Subtract personal Penetration based on original Defense, alongside Shred."""
    return (physical - round_ratio(base_physical * physical_percent, 100) if physical_percent else physical,
            magical - round_ratio(base_magical * magical_percent, 100) if magical_percent else magical)


@lru_cache(maxsize=32768)
def defense_factor_for(attack: int, physical: int, magical: int,
                       damage_type: str, ignore_percent: int = 0) -> Fraction:
    if damage_type == "mixed_true":
        return (Fraction(1) + defense_factor_for(attack, physical, magical, "mixed", ignore_percent)) / 2
    if damage_type == "true" or attack == 0:
        return Fraction(1)
    if damage_type == "physical":
        defense = Fraction(physical)
    elif damage_type == "magical":
        defense = Fraction(magical)
    elif damage_type == "mixed":
        defense = Fraction(physical + magical, 2)
    else:
        raise ValueError(f"Unknown damage type: {damage_type}")
    defense *= Fraction(str(100 - ignore_percent)) / 100
    return max(Fraction(0), (attack - defense) / attack)


def _python_round_ratio(numerator: int, denominator: int) -> int:
    """Round an exact ratio to nearest integer, with halves away from zero."""
    if not isinstance(numerator, int) or not isinstance(denominator, int):
        return round_value(Fraction(str(numerator)) / Fraction(str(denominator)))
    if denominator <= 0:
        raise ValueError("Denominator must be positive")
    if numerator < 0:
        return -((-2 * numerator + denominator) // (2 * denominator))
    return (2 * numerator + denominator) // (2 * denominator)


try:
    import os
    if os.environ.get("TWOTONE_DISABLE_NATIVE"):
        raise ImportError
    try:
        from _twotone_cy_math import round_ratio_fast as _native_round_ratio
        from _twotone_cy_math import adjust_damage_fast as _native_adjust_damage
    except ImportError:
        from _twotone_fast import round_ratio_fast as _native_round_ratio
        from _twotone_fast import adjust_damage_fast as _native_adjust_damage
except ImportError:
    _native_adjust_damage = None
    round_ratio = _python_round_ratio
else:
    def round_ratio(numerator: int, denominator: int) -> int:
        result = _native_round_ratio(numerator, denominator)
        if result is NotImplemented:
            return _python_round_ratio(numerator, denominator)
        return result


def round_value(value: Fraction | int) -> int:
    """Round to nearest whole number; exact halves round away from zero."""
    if isinstance(value, int):
        return value
    return round_ratio(value.numerator, value.denominator)


def round_percent(value: int | float) -> int | float:
    """Round percentage points to the nearest quarter, with halves away from zero."""
    if isinstance(value, int):
        return value
    if isinstance(value, float) and (value * 4).is_integer():
        quarters = int(value * 4)
        return quarters // 4 if quarters % 4 == 0 else value
    quarters = round_value(Fraction(str(value)) * 4)
    return quarters // 4 if quarters % 4 == 0 else quarters / 4


@lru_cache(maxsize=4096)
def _scaled_percent(value: int | float, percent: int) -> int | float:
    """Scale a percentage with the same quarter-point rounding as combat."""
    if percent == 100:
        return round_percent(value)
    return round_percent(Fraction(str(value)) * percent / 100)


def roll_percent(rng, chance):
    """Preserve integer rolls and support quarter-point probabilities."""
    chance = round_percent(chance)
    if isinstance(chance, int):
        roll = rng.randint(1, 100)
    else:
        roll = rng.randint(1, 400) / 4
    return roll, roll <= chance


@dataclass(frozen=True)
class Stats:
    hp: int
    attack: int
    physical_defense: int
    magical_defense: int
    speed: int
    critical_chance: float = 10

    def __post_init__(self) -> None:
        if min(self.hp, self.attack, self.speed, self.critical_chance) < 0:
            raise ValueError("HP, Attack, Speed, and Critical Chance cannot be negative")
        object.__setattr__(self, "critical_chance", round_percent(self.critical_chance))
        if self.hp == 0:
            raise ValueError("Maximum HP must be positive")


@dataclass(frozen=True)
class UnitSpec:
    unit_id: str
    name: str
    side: str
    stats: Stats
    character: str = "generic"
    ultimate_cost: int = 100
    basic_damage_type: str = "physical"
    basic_multiplier_quarters: int = 4
    starting_speed_boost_percent: int = 0
    starting_fortified_percent: int = 0
    defense_ignore_percent: int = 0
    penetration_percent: int = 0
    physical_penetration_percent: int = 0
    magical_penetration_percent: int = 0
    rune_set_strengths: tuple[tuple[str, int], ...] = ()
    # Used for controlled benchmark ablations. Normal units enable all mechanics.
    disabled_mechanics: tuple[str, ...] = ()

    @cached_property
    def _rune_strengths(self):
        """Reuse the lookup for this immutable equipped specification."""
        return dict(self.rune_set_strengths)

    @cached_property
    def armored_assault_strength(self):
        return self._rune_strengths.get("armored_assault", 0)

    @cached_property
    def sharpness_strength(self):
        return self._rune_strengths.get("sharpness", 0)

    @property
    def content_tags(self) -> frozenset[str]:
        """Static roster tags, independent of runtime event tags."""
        from content_tags import REGISTRIES
        kind = "character" if self.side == "ally" else "enemy"
        profile = REGISTRIES[kind].get(self.character)
        return profile.tags if profile else frozenset()

    def __post_init__(self) -> None:
        if self.side not in {"ally", "enemy"}:
            raise ValueError("side must be 'ally' or 'enemy'")
        for field_name in ("penetration_percent", "physical_penetration_percent", "magical_penetration_percent"):
            percent = getattr(self, field_name)
            if percent < 0:
                raise ValueError("Penetration must be nonnegative")
            object.__setattr__(self, field_name, round_percent(percent))

    def penetration(self) -> tuple[int, int]:
        return self._penetration

    @cached_property
    def _penetration(self) -> tuple[int, int]:
        if self.character == "lily" and "lily.diminishing_light" in self.disabled_mechanics:
            return self.penetration_percent, self.penetration_percent
        return (self.penetration_percent + self.physical_penetration_percent,
                self.penetration_percent + self.magical_penetration_percent)
        if self.ultimate_cost <= 0:
            raise ValueError("Ultimate cost must be positive")
        if self.basic_damage_type not in {"physical", "magical", "mixed", "mixed_true", "true"}:
            raise ValueError("Unknown damage type")
        if self.basic_multiplier_quarters < 0:
            raise ValueError("Damage multiplier cannot be negative")


@lru_cache(maxsize=32768)
def _prepare_rune_spec(spec: UnitSpec, sharpness_chance: int) -> tuple[UnitSpec, int | None]:
    """Prepare immutable permanent Rune effects once per equipped specification."""
    strengths = dict(spec.rune_set_strengths)
    sharpness = strengths.get("sharpness", 0)
    if sharpness in (50, 100) and "rune.sharpness" not in spec.disabled_mechanics:
        bonus = Fraction(sharpness_chance * sharpness, 10000)
        chance = round_percent(Fraction(str(spec.stats.critical_chance)) * (1 + bonus))
        spec = replace(spec, stats=replace(spec.stats, critical_chance=chance))
    strength = strengths.get("eternal_sun", 0)
    reduction = None
    if strength in (50, 100) and "rune.eternal_sun" not in spec.disabled_mechanics:
        cost = max(1, spec.ultimate_cost - 10 * strength // 100)
        reduction = spec.ultimate_cost - cost
        spec = replace(spec, ultimate_cost=cost)
    return spec, reduction


_OMITTED_EVENT = {"event_type": "_omitted", "event_id": ""}
_COMBAT_EVENT_TYPES = frozenset(("action.resolved", "health.damage", "chance.rolled"))
_EVENT_IDS = tuple(f"evt_{index:05d}" for index in range(4097))


@lru_cache(maxsize=64)
def _critical_multiplier_for(strength: int, damage_bonus: int) -> Fraction:
    return Fraction(3, 2) * (1 + Fraction(damage_bonus * strength, 10000))


@dataclass
class ExposedStackState:
    remaining_turns: int
    mark_instance_id: str
    vulnerability_instance_id: str


@dataclass
class VulnerabilityState:
    percent: int
    remaining_turns: int
    instance_id: str
    source_id: str


@dataclass
class ShredState:
    kind: str
    percent: int
    remaining_turns: int
    instance_id: str
    source_id: str
    stack_group: str | None = None


@dataclass
class TimedAttackBoostState:
    percent: int
    remaining_turns: int
    instance_id: str
    source_id: str
    applied_turn: int


@dataclass
class TimedCriticalBoostState:
    remaining_turns: int
    instance_id: str
    applied_turn: int


@dataclass
class ShieldState:
    amount: int
    source_id: str
    instance_id: str


@dataclass
class TauntState:
    source_id: str
    percent: int
    remaining_turns: int
    instance_id: str


@dataclass
class ReflectState:
    source_id: str
    percent: int
    remaining_turns: int
    instance_id: str
    applied_turn: int


def _effect_record(effect):
    """Serialize both reference and native combat effects."""
    record = getattr(effect, "record", None)
    return record() if record is not None else vars(effect).copy()


@dataclass
class UnitState:
    spec: UnitSpec
    current_hp: int
    energy: int
    action_progress: Fraction = Fraction(0)
    downed: bool = False
    removed: bool = False
    stunned_turns: int = 0
    enhance_stacks: int = 0
    follow_up_charges: int = 0
    next_basic_amplification_percent: int = 0
    basic_amplification_sources: list[dict[str, Any]] = field(default_factory=list)
    next_magical_amplification_sources: list[dict[str, Any]] = field(default_factory=list)
    ricochet_owner_id: str | None = None
    stun_instance_id: str | None = None
    marks: dict[str, int] = field(default_factory=dict)
    mark_instance_ids: dict[str, str] = field(default_factory=dict)
    exposed_stacks: list[ExposedStackState] = field(default_factory=list)
    vulnerability_effects: list[VulnerabilityState] = field(default_factory=list)
    shred_effects: list[ShredState] = field(default_factory=list)
    meteor_shower_charges: int = 0
    meteor_shower_instance_id: str | None = None
    shields: list[ShieldState] = field(default_factory=list)
    taunts: list[TauntState] = field(default_factory=list)
    reflect_effects: list[ReflectState] = field(default_factory=list)

    timed_attack_boosts: list[TimedAttackBoostState] = field(default_factory=list)
    timed_critical_boosts: list[TimedCriticalBoostState] = field(default_factory=list)
    blood_pact_boosts: dict[str, dict[str, Any]] = field(default_factory=dict)
    desolated_prison_turns: int = 0
    desolated_prison_applied_turn: int = -1
    desolated_prison_trigger_turn: int = -1
    desolated_prison_sources: set[str] = field(default_factory=set)
    magical_amplification_turns: int = 0
    magical_amplification_applied_turn: int = -1
    magical_amplification_instance: str | None = None
    attack_boost_percent: int = 0
    speed_boost_percent: int = 0
    slows: list[dict[str, Any]] = field(default_factory=list)
    tidal_wave_mode: int = 0
    empowered_hydration_turns: int = 0
    fortified_percent: int = 0
    bleed_stacks: list[dict[str, Any]] = field(default_factory=list)
    cosmic_veil_stacks: int = 0
    radiant_glow: dict[str, dict[str, Any]] = field(default_factory=dict)
    prismatic_field_turns: int = 0
    prismatic_field_applied_turn: int = -1
    field_attack_bonuses: dict[str, int] = field(default_factory=dict)

    @property
    def effective_critical_chance(self) -> int | float:
        if not self.timed_critical_boosts:
            return self.spec.stats.critical_chance
        bonus = CHARACTER_TUNING["dylan"]["critical_boost"] * len(self.timed_critical_boosts)
        return _scaled_percent(self.spec.stats.critical_chance, 100 + bonus)

    @property
    def effective_attack(self) -> int:
        if not self.attack_boost_percent and not self.timed_attack_boosts and not self.field_attack_bonuses:
            return self.spec.stats.attack
        boost = (self.attack_boost_percent + sum(b.percent for b in self.timed_attack_boosts)
                 + sum(self.field_attack_bonuses.values()))
        return round_ratio(self.spec.stats.attack * (100 + boost), 100)

    @property
    def effective_speed(self) -> int:
        if not self.slows and not self.speed_boost_percent:
            return max(1, self.spec.stats.speed)
        slow = sum(effect["percent"] for effect in self.slows)
        return max(1, round_ratio(self.spec.stats.speed * (100 + self.speed_boost_percent - slow), 100))

    @property
    def effective_defenses(self) -> tuple[int, int]:
        if not self.shred_effects:
            return self.spec.stats.physical_defense, self.spec.stats.magical_defense
        physical = sum(e.percent for e in self.shred_effects if e.kind in ("both", "physical"))
        magical = sum(e.percent for e in self.shred_effects if e.kind in ("both", "magical"))
        return (shredded_defense(self.spec.stats.physical_defense, physical),
                shredded_defense(self.spec.stats.magical_defense, magical))

    @property
    def damage_attack(self) -> int:
        """Attack value for damage calculations, including Armored Assault."""
        strength = self.spec.armored_assault_strength
        attack = self.effective_attack
        if strength not in (50, 100) or "rune.armored_assault" in self.spec.disabled_mechanics:
            return attack
        tuning = RUNE_TUNING["armored_assault"]
        physical, magical = self.effective_defenses
        budget = tuning["budget_per_damage_point"]
        multiplier = tuning["defense_multiplier_halves" if strength == 100
                            else "two_piece_defense_multiplier_halves"]
        return round_ratio((physical + magical) * multiplier * budget
                           + 2 * attack * tuning["attack_budget_per_point"], 2 * budget)

    @property
    def vulnerability_percent(self) -> int:
        if not self.vulnerability_effects:
            return 0
        return sum(effect.percent for effect in self.vulnerability_effects)

    @property
    def alive(self) -> bool:
        return not self.downed and not self.removed


try:
    import os as _state_os
    if _state_os.environ.get("TWOTONE_DISABLE_NATIVE"):
        raise ImportError
    import _twotone_cy_state as _cy_state
    from _twotone_cy_state import (FastUnitState as _FastUnitState,
                                   living_ids_fast as _living_ids_fast, outcome_fast as _outcome_fast,
                                   resolve_hit_fast as _resolve_hit_fast,
                                   tick_statuses_fast as _tick_statuses_fast,
                                   tick_reflect_fast as _tick_reflect_fast,
                                   tick_taunts_fast as _tick_taunts_fast,
                                   tick_blood_pact_fast as _tick_blood_pact_fast,
                                   tick_bleed_fast as _tick_bleed_fast,
                                   end_slow_fast as _end_slow_fast,
                                   tick_timed_attack_boosts_fast as _tick_timed_attack_boosts_fast,
                                   tick_critical_boosts_fast as _tick_critical_boosts_fast,
                                   tick_lily_amplification_fast as _tick_lily_amplification_fast,
                                   tick_radiant_glow_fast as _tick_radiant_glow_fast,
                                   tick_prismatic_field_fast as _tick_prismatic_field_fast,
                                   end_blood_effects_fast as _end_blood_effects_fast,
                                   resolve_lethality_fast as _resolve_lethality_fast)
except ImportError:
    _cy_state = None
    _FastUnitState = _living_ids_fast = _outcome_fast = None
    _resolve_hit_fast = _tick_statuses_fast = _resolve_lethality_fast = None
    _tick_reflect_fast = None
    _tick_taunts_fast = None
    _tick_blood_pact_fast = None
    _tick_bleed_fast = None
    _end_slow_fast = None
    _tick_timed_attack_boosts_fast = None
    _tick_critical_boosts_fast = None
    _tick_lily_amplification_fast = None
    _tick_radiant_glow_fast = None
    _tick_prismatic_field_fast = None
    _end_blood_effects_fast = None


@lru_cache(maxsize=4096)
def blast_target_options(formation: tuple[str, ...], living: tuple[str, ...]):
    """Return ordered blast scores and tied centers for a living formation."""
    if _cy_state:
        return _cy_state.blast_scores_fast(formation, living)
    scores = []
    for uid in living:
        index = formation.index(uid)
        scores.append((uid, sum(other in living for other in
                                formation[max(0, index - 1):index + 2])))
    maximum = max((count for _, count in scores), default=0)
    return tuple(scores), tuple(uid for uid, count in scores if count == maximum)


def soul_spec(unit_id: str = "soul") -> UnitSpec:
    return UnitSpec(unit_id, "Soul", "ally", Stats(*CHARACTER_STATS["soul"]),
                    character="soul", basic_damage_type="true",
                    basic_multiplier_quarters=CHARACTER_TUNING["soul"]["basic_quarters"])


def dawn_spec(unit_id: str = "dawn") -> UnitSpec:
    return UnitSpec(unit_id, "Dawn", "ally", Stats(*CHARACTER_STATS["dawn"]),
                    character="dawn", ultimate_cost=CHARACTER_TUNING["dawn"]["ultimate_cost"], basic_damage_type="magical",
                    basic_multiplier_quarters=CHARACTER_TUNING["dawn"]["basic_quarters"])


def dylan_spec(unit_id: str = "dylan") -> UnitSpec:
    return UnitSpec(unit_id, "Dylan", "ally", Stats(*CHARACTER_STATS["dylan"]),
                    character="dylan", basic_damage_type="physical",
                    basic_multiplier_quarters=CHARACTER_TUNING["dylan"]["basic_quarters"])


def luna_spec(unit_id: str = "luna") -> UnitSpec:
    return UnitSpec(unit_id, "Luna", "ally", Stats(*CHARACTER_STATS["luna"]),
                    character="luna", basic_damage_type="mixed",
                    basic_multiplier_quarters=CHARACTER_TUNING["luna"]["basic_quarters"])


def logan_spec(unit_id: str = "logan") -> UnitSpec:
    return UnitSpec(unit_id, "Logan", "ally", Stats(*CHARACTER_STATS["logan"]),
                    character="logan", basic_damage_type="magical",
                    basic_multiplier_quarters=CHARACTER_TUNING["logan"]["basic_quarters"])


def lily_spec(unit_id: str = "lily") -> UnitSpec:
    return UnitSpec(unit_id, "Lily", "ally", Stats(*CHARACTER_STATS["lily"]),
                    character="lily", ultimate_cost=CHARACTER_TUNING["lily"]["ultimate_cost"], basic_damage_type="magical",
                    basic_multiplier_quarters=CHARACTER_TUNING["lily"]["basic_quarters"], magical_penetration_percent=CHARACTER_TUNING["lily"]["magical_penetration"])


def tsunade_spec(unit_id: str = "tsunade") -> UnitSpec:
    return UnitSpec(unit_id, "Tsunade", "ally", Stats(*CHARACTER_STATS["tsunade"]),
                    character="tsunade", basic_damage_type="physical",
                    basic_multiplier_quarters=CHARACTER_TUNING["tsunade"]["basic_quarters"])


def aurora_spec(unit_id: str = "aurora") -> UnitSpec:
    return UnitSpec(unit_id, "Aurora", "ally", Stats(*CHARACTER_STATS["aurora"]),
                    character="aurora", ultimate_cost=CHARACTER_TUNING["aurora"]["ultimate_cost"],
                    basic_damage_type="true", basic_multiplier_quarters=CHARACTER_TUNING["aurora"]["basic_quarters"])


def angel_spec(unit_id: str = "angel") -> UnitSpec:
    return UnitSpec(unit_id, "Angel", "ally", Stats(*CHARACTER_STATS["angel"]),
                    character="angel", ultimate_cost=CHARACTER_TUNING["angel"]["ultimate_cost"],
                    basic_damage_type="magical",
                    basic_multiplier_quarters=CHARACTER_TUNING["angel"]["basic_quarters"])


def shade_spec(unit_id: str = "shade") -> UnitSpec:
    return UnitSpec(unit_id, "Shade", "ally", Stats(*CHARACTER_STATS["shade"]),
                    character="shade", ultimate_cost=CHARACTER_TUNING["shade"]["ultimate_cost"],
                    basic_damage_type="mixed",
                    basic_multiplier_quarters=CHARACTER_TUNING["shade"]["basic_quarters"])


def enemy_spec(unit_id: str, name: str, stats: Stats, *,
               damage_type: str = "physical", multiplier: Fraction = Fraction(1)) -> UnitSpec:
    quarters = round_value(Fraction(multiplier) * 4)
    return UnitSpec(unit_id, name, "enemy", stats, basic_damage_type=damage_type,
                    basic_multiplier_quarters=quarters)


_NativeBattleFields = _cy_state.NativeBattleFields if _cy_state else object


class _BattleCore(_NativeBattleFields):
    """Battle state and deterministic action resolver.

    The caller controls the player: inspect ``ready_turns`` and
    ``available_actions``, then call ``start_turn`` and ``act``. Equal-time
    turns are returned together; the caller chooses among them instead of the
    engine silently applying an unapproved tie-break rule.
    """

    minimal_events = False
    _fast_state = False

    @property
    def events(self) -> list[dict[str, Any]]:
        """Expose the usual mutable list, materializing compact records on demand."""
        if _cy_state and isinstance(self._event_log, _cy_state.NativeEventLog):
            self._event_log = list(self._event_log)
        return self._event_log

    @events.setter
    def events(self, value):
        self._event_log = value

    def __init__(self, allies: Iterable[UnitSpec], enemies: Iterable[UnitSpec]):
        if not hasattr(self, "critical_rng"):
            self.critical_rng = random.Random(0)
        if not hasattr(self, "mechanic_rng"):
            self.mechanic_rng = random.Random(0)
        self.target_random = random.Random(0)
        self._taunt_redirects: dict[str, dict[str, str]] = {}
        specs = list(allies) + list(enemies)
        original_ultimate_costs = {spec.unit_id: spec.ultimate_cost for spec in specs}
        # Permanent Rune effects use the equipped stats at battle initialization.
        eternal_sun_reductions = {}
        for index, spec in enumerate(specs):
            prepared, reduction = _prepare_rune_spec(spec, RUNE_TUNING["sharpness"]["critical_chance"])
            specs[index] = prepared
            if reduction is not None:
                eternal_sun_reductions[spec.unit_id] = reduction
        if not specs:
            raise ValueError("A battle requires at least one unit")
        ids = [spec.unit_id for spec in specs]
        if len(set(ids)) != len(ids):
            raise ValueError("Unit IDs must be unique")
        if not any(spec.side == "ally" for spec in specs):
            raise ValueError("A battle requires at least one ally")
        if not any(spec.side == "enemy" for spec in specs):
            raise ValueError("A battle requires at least one enemy")

        ally_specs = [spec for spec in specs if spec.side == "ally"]
        self.cycle_value = round_ratio(sum((spec.stats.speed for spec in ally_specs)), len(ally_specs))
        if self.cycle_value <= 0:
            raise ValueError("Average ally Speed must produce a positive Cycle Value")
        dawn_count = sum(spec.character == "dawn" and
                         "dawn.investment_passive" not in spec.disabled_mechanics
                         for spec in ally_specs)
        self.skill_points = 3 + CHARACTER_TUNING["dawn"]["trust_fund_sp"] * dawn_count
        self.max_skill_points = 5 + CHARACTER_TUNING["dawn"]["trust_fund_sp"] * dawn_count
        self.units: dict[str, UnitState] = {}
        self.formation: dict[str, list[str]] = {
            "ally": [spec.unit_id for spec in specs if spec.side == "ally"],
            "enemy": [spec.unit_id for spec in specs if spec.side == "enemy"],
        }
        state_type = _FastUnitState if _cy_state and _FastUnitState else UnitState
        self._fast_state = state_type is _FastUnitState
        for spec in specs:
            energy = (round_ratio(original_ultimate_costs[spec.unit_id] * 40, 100)
                      if spec.side == "ally" else 0)
            self.units[spec.unit_id] = state_type(
                spec=spec, current_hp=spec.stats.hp, energy=energy,
                follow_up_charges=5 if spec.character == "soul" else 0,
                cosmic_veil_stacks=CHARACTER_TUNING["aurora"]["veil_stacks"] if spec.character == "aurora" else 0,
                speed_boost_percent=spec.starting_speed_boost_percent,
                fortified_percent=spec.starting_fortified_percent)
        if self._fast_state:
            # Keep the roster and formation in the same native storage as effects.
            self.units = _cy_state.NativeEffectMap(self.units)
            self.formation = _cy_state.NativeEffectMap(
                (side, _cy_state.NativeEffectVector(order))
                for side, order in self.formation.items())
        if self.minimal_events:
            self._energy_ready_allies = {
                uid for uid in self.formation["ally"]
                if self.units[uid].energy >= self.units[uid].spec.ultimate_cost
            }
        self._shadow_cast_sources = tuple(
            self.units[uid] for uid in self.formation["ally"]
            if self.units[uid].spec.character == "shade"
            and "shade.shadow_cast" not in self.units[uid].spec.disabled_mechanics)
        self._event_log = (_cy_state.NativeEventLog()
                           if self._fast_state and self.minimal_events and _cy_state else [])
        self.sequence = 0
        self.elapsed_cycles = Fraction(0)
        self.active_actor_id: str | None = None
        self.turn_counter = 0
        battle_started = self._emit("battle.started", "system.battle_start", None, None,
                   [],
                   amount={"cycle_value": self.cycle_value,
                           "skill_points": self.skill_points,
                           "maximum_skill_points": self.max_skill_points,
                           "starting_sp_sources": {
                               spec.unit_id: CHARACTER_TUNING["dawn"]["trust_fund_sp"] for spec in ally_specs
                               if spec.character == "dawn" and
                               "dawn.investment_passive" not in spec.disabled_mechanics},
                           "ultimate_costs": {
                               uid: unit.spec.ultimate_cost for uid, unit in self.units.items()},
                           "eternal_sun_cost_reductions": eternal_sun_reductions,
                           "starting_energy": {
                               uid: unit.energy for uid, unit in self.units.items()},
                           "starting_hp": {uid: unit.current_hp for uid, unit in self.units.items()},
                           "rotation_values": {
                               uid: str(Fraction(unit.effective_speed, self.cycle_value))
                               for uid, unit in self.units.items()}})
        self._emit("cycle.started", "system.cycle", None, None,
                   ["domain.turn_order", "trigger.cycle_start"],
                   amount={"cycle_number": 1})
        for spec in ally_specs:
            if spec.character == "aurora":
                self._emit("passive.active", "aurora.cosmic_veil", spec.unit_id, spec.unit_id,
                           ["trigger.passive", "domain.resource"],
                           amount={"cosmic_veil_stacks": self.units[spec.unit_id].cosmic_veil_stacks})
            if spec.character == "tsunade":
                self._momentum(self.units[spec.unit_id], 1, battle_started, "battle_start", percent=25)
            if spec.character == "lily" and "lily.diminishing_light" not in spec.disabled_mechanics:
                self._emit("passive.active", "lily.diminishing_light", spec.unit_id, spec.unit_id,
                           ["trigger.passive", "effect.penetration", "effect.magical_penetration"],
                           amount={"magical_penetration_percent": spec.penetration()[1],
                                   "permanent": True})
            if spec.character == "logan" and "logan.blood_pact" not in spec.disabled_mechanics:
                for uid in self.formation["ally"]:
                    self._emit("status.applied", "logan.blood_pact", spec.unit_id, uid,
                               ["domain.status", "effect.buff", "effect.siphon"],
                               amount={"percent": CHARACTER_TUNING["logan"]["siphon"], "permanent": True})

    def _omit_event(self) -> str:
        """Reserve an event ID in minimal mode without constructing its payload."""
        self.sequence += 1
        event_id = (_EVENT_IDS[self.sequence] if self.sequence < len(_EVENT_IDS)
                    else f"evt_{self.sequence:05d}")
        self._event_log.append(_OMITTED_EVENT)
        return event_id

    def _emit(self, event_type: str, mechanic_id: str, actor_id: str | None,
              target_id: str | None, tags: list[str], *,
              amount: dict[str, Any] | None = None,
              state_change: dict[str, Any] | None = None,
              caused_by: list[str] | None = None,
              duration: dict[str, Any] | None = None,
              effect_instance_id: str | None = None,
              damage_type: str | None = None,
              target_shape: str | None = None,
              damage_distribution: str | None = None,
              multiplier_quarters: int | None = None,
              cycle_number: int | None = None) -> str:
        if _cy_state and not getattr(self, "compact_events", False):
            return _cy_state.emit_full_event(
                self, event_type, mechanic_id, actor_id, target_id, tags,
                amount=amount, state_change=state_change, caused_by=caused_by,
                duration=duration, effect_instance_id=effect_instance_id,
                damage_type=damage_type, target_shape=target_shape,
                damage_distribution=damage_distribution, multiplier_quarters=multiplier_quarters,
                cycle_number=cycle_number)
        if (self.minimal_events and self.compact_events
                and event_type not in _COMBAT_EVENT_TYPES):
            return self._omit_event()
        self.sequence += 1
        event_id = (_EVENT_IDS[self.sequence] if self.sequence < len(_EVENT_IDS)
                    else f"evt_{self.sequence:05d}")
        if getattr(self, "compact_events", False):
            # Combat still reads IDs, causes, tags and amounts for Echo, Rune
            # triggers and enemy passives. Timeline/report metadata is omitted.
            event = {"event_id": event_id, "event_type": event_type,
                     "mechanic_id": mechanic_id, "actor_id": actor_id,
                     "target_id": target_id, "tags": tags,
                     "amount": amount or {}, "caused_by": caused_by or []}
            self._event_log.append(event)
            return event_id
        cycle_number = (cycle_number if cycle_number is not None else
                        self.elapsed_cycles.numerator // self.elapsed_cycles.denominator + 1)
        actor = self.units.get(actor_id) if actor_id else None
        rotation = (Fraction(actor.effective_speed, self.cycle_value)
                    if actor else None)
        event = {
            "schema_version": "1.0", "event_id": event_id,
            "battle_id": "battle_01", "sequence": self.sequence,
            "round": cycle_number,
            "turn_id": f"turn_{self.turn_counter:05d}" if self.turn_counter else None,
            "cycle_id": f"cycle_{cycle_number:05d}",
            "cycle_number": cycle_number,
            "elapsed_cycles_exact": str(self.elapsed_cycles),
            "event_type": event_type, "mechanic_id": mechanic_id,
            "actor_id": actor_id, "target_id": target_id,
            "tags": list(dict.fromkeys(tags)), "amount": amount or {},
            "state_change": state_change,
            "caused_by": caused_by or [], "duration": duration,
            "effect_instance_id": effect_instance_id,
            "cycle_value": self.cycle_value,
            "damage_type": damage_type, "target_shape": target_shape,
            "damage_distribution": damage_distribution,
            "multiplier_quarters": multiplier_quarters,
            "rotation_value": ({"numerator": rotation.numerator,
                                "denominator": rotation.denominator} if rotation else None),
        }
        self._event_log.append(event)
        return event_id

    def state(self) -> dict[str, Any]:
        if self._fast_state and _cy_state:
            return _cy_state.battle_state_fast(self)
        return {
            "cycle_value": self.cycle_value,
            "elapsed_cycles": f"{self.elapsed_cycles.numerator}/{self.elapsed_cycles.denominator}",
            "skill_points": self.skill_points,
            "maximum_skill_points": self.max_skill_points,
            "active_actor_id": self.active_actor_id,
            "units": {
                unit_id: {
                    "name": unit.spec.name, "side": unit.spec.side,
                    "hp": unit.current_hp, "max_hp": unit.spec.stats.hp,
                    "critical_chance": self._critical_chance(unit),
                    "critical_boost_stacks": len(unit.timed_critical_boosts),
                    "blood_pact_empowered_turns": {
                        source: boost["remaining_turns"] for source, boost in unit.blood_pact_boosts.items()},
                    "desolated_prison_turns": unit.desolated_prison_turns,
                    "energy": unit.energy, "ultimate_cost": unit.spec.ultimate_cost,
                    "attack": unit.effective_attack, "speed": unit.effective_speed,
                    "attack_boost_percent": unit.attack_boost_percent,
                    "fortified_percent": min(50, unit.fortified_percent),
                    "bleed_stacks": len(unit.bleed_stacks),
                    "action_progress": f"{unit.action_progress.numerator}/{unit.action_progress.denominator}",
                    "downed": unit.downed, "removed": unit.removed,
                    "stunned_turns": unit.stunned_turns,
                    "enhance_stacks": unit.enhance_stacks,
                    "next_basic_amplification_percent": unit.next_basic_amplification_percent,
                    "next_magical_amplification_percent": sum(
                        s["percent"] for s in unit.next_magical_amplification_sources),
                    "rune_sets": self.rune_state(unit_id),
                    "follow_up_charges": unit.follow_up_charges,
                    "marks": dict(unit.marks),
                    "mark_stacks": {"exposed": len(unit.exposed_stacks)},
                    "exposed_mark_durations": [
                        stack.remaining_turns for stack in unit.exposed_stacks],
                    "physical_defense": unit.effective_defenses[0],
                    "magical_defense": unit.effective_defenses[1],
                    "shred_sources": [{"kind": e.kind, "percent": e.percent,
                                       "remaining_turns": e.remaining_turns,
                                       "source_id": e.source_id, "instance_id": e.instance_id}
                                      for e in unit.shred_effects],
                    "vulnerability_percent": unit.vulnerability_percent,
                    "vulnerability_sources": [
                        {"percent": effect.percent,
                         "remaining_turns": effect.remaining_turns,
                         "effect_instance_id": effect.instance_id}
                        for effect in unit.vulnerability_effects],
                    "meteor_shower_charges": unit.meteor_shower_charges,
                    "shield": sum(shield.amount for shield in unit.shields),
                    "shield_sources": [_effect_record(shield) for shield in unit.shields],
                    "taunts": [_effect_record(taunt) for taunt in unit.taunts],
                    "reflect_sources": [_effect_record(effect) for effect in unit.reflect_effects],
                    "cosmic_veil_stacks": unit.cosmic_veil_stacks,
                    "radiant_glow": {k: v.copy() for k, v in unit.radiant_glow.items()},
                    "prismatic_field_turns": unit.prismatic_field_turns,
                    "tidal_wave_mode": unit.tidal_wave_mode + 1,
                    "empowered_hydration_turns": unit.empowered_hydration_turns,
                    "slows": [effect.copy() for effect in unit.slows],
                } for unit_id, unit in self.units.items()
            },
        }

    @property
    def outcome(self) -> str | None:
        if self._fast_state:
            result = _outcome_fast(self.units, self.formation)
            if result is not NotImplemented:
                return result
        if not any(self.units[uid].alive for uid in self.formation["enemy"]):
            return "ally_victory"
        if not any(self.units[uid].alive for uid in self.formation["ally"]):
            return "enemy_victory"
        return None

    def apply_stun(self, target_id: str, turns: int, source_id: str, *,
                   caused_by: list[str] | None = None) -> None:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_stun_fast(self, target_id, turns, source_id, caused_by=caused_by)
        source = self.units.get(source_id)
        if source and "status.stun" in source.spec.disabled_mechanics:
            return
        if turns <= 0:
            raise ValueError("Stun duration must be a positive whole number")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Stun requires a living target")
        if target.stunned_turns:
            raise ValueError("Refreshing or stacking an existing Stun is not standardized yet")
        target.stunned_turns = turns
        instance_id = self._emit("status.applied", "status.stun", source_id, target_id,
                   ["domain.status", "effect.debuff", "effect.control", "target.ally" if target.spec.side == "ally" else "target.enemy"],
                   amount={"duration": turns, "unit": "target_turns"},
                   state_change={"field": "stunned_turns", "before": 0, "after": turns},
                   duration={"value": turns, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": turns}, caused_by=caused_by)
        target.stun_instance_id = instance_id

    def grant_shield(self, target_id: str, amount: int, source_id: str,
                     *, caused_by: list[str] | None = None,
                     mechanic_id: str = "logan.blood_shield") -> int:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.grant_shield_fast(self, target_id, amount, source_id, caused_by=caused_by, mechanic_id=mechanic_id)
        if amount < 0:
            raise ValueError("Shield cannot be negative")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Shield requires a living target")
        if not amount:
            return 0
        before = sum(s.amount for s in target.shields)
        instance = self._emit(
            "shield.granted", mechanic_id, source_id, target_id,
            ["domain.health", "effect.shield"],
            amount={"granted": amount, "unit": "HP"},
            state_change={"field": "shield", "before": before, "after": before + amount},
            caused_by=caused_by, duration={"unit": "until_depleted"})
        target.shields.append(ShieldState(amount, source_id, instance))
        return amount

    def apply_reflect(self, target_id: str, percent: int, turns: int, source_id: str,
                      *, caused_by: list[str] | None = None) -> str:
        """Grant a timed Reflect source. Each source is tracked independently."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_reflect_fast(self, target_id, percent, turns, source_id, caused_by=caused_by)
        percent = round_percent(percent)
        if percent <= 0 or type(turns) is not int or turns <= 0:
            raise ValueError("Reflect percentage and duration must be positive")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Reflect requires a living target")
        if source_id not in self.units:
            raise ValueError("Reflect requires a valid source")
        instance = self._emit(
            "status.applied", "status.reflect", source_id, target_id,
            ["domain.status", "effect.buff", "effect.reflect"],
            amount={"reflect_percent": percent}, caused_by=caused_by,
            duration={"value": turns, "unit": "target_turns",
                      "tick_at": "turn_end", "remaining": turns})
        target.reflect_effects.append(ReflectState(
            source_id, percent, turns, instance, self.turn_counter))
        return instance

    def _tick_reflect(self, target: UnitState) -> None:
        if self._fast_state and _tick_reflect_fast and _tick_reflect_fast(self, target):
            return
        for effect in list(target.reflect_effects):
            if effect.applied_turn == self.turn_counter:
                continue
            effect.remaining_turns -= 1
            self._emit("status.ticked", "status.reflect", effect.source_id,
                       target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                       amount={"remaining": effect.remaining_turns},
                       effect_instance_id=effect.instance_id)
            if effect.remaining_turns <= 0:
                target.reflect_effects.remove(effect)
                self._emit("status.expired", "status.reflect", effect.source_id,
                           target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                           amount={"reason": "duration_elapsed"},
                           effect_instance_id=effect.instance_id)

    def _resolve_reflect(self, attacker: UnitState, defender: UnitState,
                         damage_event_id: str, absorbed: int) -> None:
        if self._fast_state and _cy_state and isinstance(attacker, _FastUnitState):
            return _cy_state.resolve_reflect_fast(self, attacker, defender, damage_event_id, absorbed)
        if absorbed <= 0 or not attacker.alive or attacker is defender:
            return
        for effect in defender.reflect_effects:
            if not attacker.alive:
                break
            amount = round_ratio(absorbed * effect.percent, 100)
            if not amount:
                continue
            reaction = self._emit(
                "action.resolved", "mechanic.reflect", defender.spec.unit_id, attacker.spec.unit_id,
                ["trigger.reaction", "effect.reflect", "damage.true"],
                amount={"source_damage": absorbed, "reflect_percent": effect.percent,
                        "requested": amount, "grant_source_id": effect.source_id},
                caused_by=[damage_event_id, effect.instance_id])
            lost = self._fixed_hp_damage(attacker, amount, defender.spec.unit_id, "mechanic.reflect",
                                         caused_by=[reaction], reaction=True)
            self._siphon(defender, lost, reaction)

    def _on_attack_received(self, attacker: UnitState, defender: UnitState,
                            damage_event_id: str, hp_lost: int, shield_absorbed: int) -> None:
        if self._fast_state and _cy_state and isinstance(attacker, _FastUnitState):
            return _cy_state.on_attack_received_fast(self, attacker, defender, damage_event_id, hp_lost, shield_absorbed)
        self._resolve_reflect(attacker, defender, damage_event_id, hp_lost + shield_absorbed)

    def _absorb_shields(self, target: UnitState, damage: int,
                        caused_by: str) -> int:
        if self._fast_state and _cy_state:
            result = _cy_state.absorb_shields_fast(self, target, damage, caused_by)
            if result is not NotImplemented:
                return result
        # Consume older pools first while retaining each shield source.
        remaining = damage
        for shield in list(target.shields):
            if remaining <= 0:
                break
            absorbed = min(shield.amount, remaining)
            before = shield.amount
            shield.amount -= absorbed
            remaining -= absorbed
            self._emit("shield.absorbed", "status.shield", shield.source_id,
                       target.spec.unit_id, ["domain.health", "effect.shield"],
                       amount={"absorbed": absorbed, "unit": "HP"},
                       state_change={"field": "shield_pool", "before": before,
                                     "after": shield.amount},
                       caused_by=[caused_by, shield.instance_id],
                       effect_instance_id=shield.instance_id)
            if shield.amount == 0:
                target.shields.remove(shield)
        return remaining

    def apply_taunt(self, target_id: str, percent: int, turns: int,
                    source_id: str, *, refresh: bool = False,
                    caused_by: list[str] | None = None) -> None:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_taunt_fast(self, target_id, percent, turns, source_id,
                                              refresh=refresh, caused_by=caused_by)
        percent = round_percent(percent)
        target, source = self.units[target_id], self.units[source_id]
        if not 0 < percent <= 100 or turns <= 0:
            raise ValueError("Taunt requires a chance from 1 to 100 and positive duration")
        if not target.alive or not source.alive or target.spec.side == source.spec.side:
            raise ValueError("Taunt requires living opponents")
        existing = next((t for t in target.taunts if t.source_id == source_id), None)
        if refresh and existing:
            before = existing.remaining_turns
            existing.remaining_turns = turns
            existing.percent = percent
            self._emit("status.refreshed", "status.taunt", source_id, target_id,
                       ["domain.status", "effect.debuff", "effect.taunt"],
                       amount={"chance_percent": percent, "remaining": turns},
                       state_change={"field": "taunt_duration", "before": before,
                                     "after": turns}, caused_by=caused_by,
                       effect_instance_id=existing.instance_id,
                       duration={"value": turns, "unit": "target_turns",
                                 "remaining": turns})
            return
        instance = self._emit("status.applied", "status.taunt", source_id, target_id,
                              ["domain.status", "effect.debuff", "effect.taunt"],
                              amount={"chance_percent": percent, "duration": turns,
                                      "refresh_on_reapplication": refresh},
                              caused_by=caused_by,
                              duration={"value": turns, "unit": "target_turns",
                                        "remaining": turns})
        target.taunts.append(TauntState(source_id, percent, turns, instance))

    def resolve_taunt(self, actor_id: str, normal_target: str | None,
                      shape: str = "single") -> str | None:
        """Override a primary target in application order; AoE has no primary."""
        if self._fast_state and _cy_state and isinstance(self.units.get(actor_id), _FastUnitState):
            return _cy_state.resolve_taunt_fast(self, actor_id, normal_target, shape)
        actor = self.units[actor_id]
        self._taunt_redirects.pop(actor_id, None)
        if shape == "aoe":
            return normal_target
        rng = getattr(self, "rng", self.target_random)
        for taunt in list(actor.taunts):
            source = self.units.get(taunt.source_id)
            if source is not None and source.downed:
                continue
            if source is None or source.removed:
                actor.taunts.remove(taunt)
                self._emit("status.expired", "status.taunt", taunt.source_id, actor_id,
                           ["domain.status", "effect.debuff", "effect.taunt"],
                           amount={"reason": "source_unavailable"},
                           effect_instance_id=taunt.instance_id)
                continue
            chance = self._proc_chance(source, taunt.percent)
            roll, success = roll_percent(rng, chance)
            self._emit("chance.rolled", "status.taunt", taunt.source_id, actor_id,
                       ["domain.random", "domain.targeting", "effect.taunt"],
                       amount={"roll": roll, "chance_percent": chance,
                               "success": success},
                       effect_instance_id=taunt.instance_id)
            if success:
                if normal_target is not None and normal_target != taunt.source_id:
                    self._taunt_redirects[actor_id] = {
                        "source_id": taunt.source_id, "normal_target": normal_target}
                return taunt.source_id
        return normal_target

    def _tick_taunts(self, target: UnitState) -> None:
        if self._fast_state and _tick_taunts_fast and _tick_taunts_fast(self, target):
            return
        for taunt in list(target.taunts):
            taunt.remaining_turns -= 1
            if taunt.remaining_turns <= 0 or self.units[taunt.source_id].removed:
                target.taunts.remove(taunt)
                self._emit("status.expired", "status.taunt", taunt.source_id,
                           target.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                           amount={"reason": "duration_elapsed" if taunt.remaining_turns <= 0
                                   else "source_unavailable"},
                           effect_instance_id=taunt.instance_id)

    def _siphon(self, actor: UnitState, hp_lost: int, cause: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.siphon_fast(self, actor, hp_lost, cause)
        if actor.spec.side != "ally" or not actor.alive or hp_lost <= 0:
            return
        sources = [uid for uid in self.formation["ally"]
                   if self.units[uid].spec.character == "logan"
                   and "logan.blood_pact" not in self.units[uid].spec.disabled_mechanics]
        if not sources:
            return
        tuning = CHARACTER_TUNING["logan"]
        percent = sum(tuning["empowered_siphon"] if uid in actor.blood_pact_boosts
                      else tuning["siphon"] for uid in sources)
        requested = round_ratio(hp_lost * percent, 100)
        before = actor.current_hp
        applied = min(requested, max(0, actor.spec.stats.hp - before))
        actor.current_hp += applied
        self._emit("health.heal", "logan.blood_pact", sources[0], actor.spec.unit_id,
                   ["domain.health", "effect.siphon", "effect.heal", "metric.hp_restored"],
                   amount={"source_hp_lost": hp_lost, "percent": percent,
                           "source_ids": sources, "requested": requested,
                           "applied": applied, "unapplied": requested - applied, "unit": "HP"},
                   state_change={"field": "current_hp", "before": before,
                                 "after": actor.current_hp}, caused_by=[cause])

    def _empower_blood_pact(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.empower_blood_pact_fast(self, actor)
        if "logan.blood_pact" in actor.spec.disabled_mechanics:
            return
        tuning = CHARACTER_TUNING["logan"]
        for uid in self._living_ids("ally"):
            ally = self.units[uid]
            source = actor.spec.unit_id
            existing = ally.blood_pact_boosts.get(source)
            instance = existing["instance_id"] if existing else f"evt_{self.sequence + 1:05d}"
            ally.blood_pact_boosts[source] = {
                "remaining_turns": tuning["siphon_turns"],
                "applied_turn": self.turn_counter if self.active_actor_id == uid else -1,
                "instance_id": instance,
            }
            self._emit("status.refreshed" if existing else "status.applied",
                       "logan.blood_pact.empowered", source, uid,
                       ["domain.status", "effect.buff", "effect.siphon"],
                       amount={"percent": tuning["empowered_siphon"]},
                       duration={"value": tuning["siphon_turns"], "unit": "target_turns",
                                 "tick_at": "turn_end", "remaining": tuning["siphon_turns"]},
                       effect_instance_id=instance)

    def _tick_blood_pact(self, unit: UnitState) -> None:
        if self._fast_state and _tick_blood_pact_fast and _tick_blood_pact_fast(self, unit):
            return
        for source, boost in list(unit.blood_pact_boosts.items()):
            if boost["applied_turn"] == self.turn_counter:
                continue
            boost["remaining_turns"] -= 1
            if not boost["remaining_turns"]:
                del unit.blood_pact_boosts[source]
                self._emit("status.expired", "logan.blood_pact.empowered", source,
                           unit.spec.unit_id, ["domain.status", "effect.buff", "effect.siphon"],
                           amount={"reason": "duration_elapsed", "percent": CHARACTER_TUNING["logan"]["siphon"]},
                           effect_instance_id=boost["instance_id"])

    def apply_vulnerability(self, target_id: str, percent: int, turns: int,
                            source_id: str, *, caused_by: list[str] | None = None,
                            mechanic_id: str = "status.vulnerability") -> str:
        """Add a timed Vulnerability source; percentages stack additively."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_vulnerability_fast(self, target_id, percent, turns, source_id, caused_by=caused_by, mechanic_id=mechanic_id)
        percent = round_percent(percent)
        if percent <= 0 or turns <= 0:
            raise ValueError("Vulnerability percent and duration must be positive whole numbers")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Vulnerability requires a living target")
        before = target.vulnerability_percent
        instance_id = f"evt_{self.sequence + 1:05d}"
        instance_id = self._emit(
            "status.applied", mechanic_id, source_id, target_id,
            ["domain.status", "effect.debuff",
             "target.ally" if target.spec.side == "ally" else "target.enemy"],
            amount={"vulnerability_percent": percent,
                    "unit": "percentage_points"},
            state_change={"field": "vulnerability_percent", "before": before,
                          "after": before + percent},
            caused_by=caused_by,
            duration={"value": turns, "unit": "target_turns",
                      "tick_at": "turn_start", "remaining": turns},
            effect_instance_id=instance_id)
        target.vulnerability_effects.append(VulnerabilityState(
            percent=percent, remaining_turns=turns, instance_id=instance_id,
            source_id=source_id))
        return instance_id

    def apply_shred(self, target_id: str, percent: int, turns: int, source_id: str,
                    *, kind: str = "both", mechanic_id: str = "status.shred",
                    caused_by: list[str] | None = None,
                    stack_group: str | None = None) -> str:
        """Apply a timed Defense reduction. Each source is tracked independently."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_shred_fast(self, target_id, percent, turns, source_id, kind=kind, mechanic_id=mechanic_id, caused_by=caused_by, stack_group=stack_group)
        if kind not in {"both", "physical", "magical"}:
            raise ValueError("Shred kind must be both, physical, or magical")
        percent = round_percent(percent)
        if type(turns) is not int or percent <= 0 or turns <= 0:
            raise ValueError("Shred percent and duration must be positive")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Shred requires a living target")
        before = target.effective_defenses
        instance_id = f"evt_{self.sequence + 1:05d}"
        target.shred_effects.append(ShredState(kind, percent, turns, instance_id, source_id, stack_group))
        after = target.effective_defenses
        tags = ["domain.status", "effect.debuff", "effect.shred"]
        if kind in {"both", "physical"}:
            tags.append("effect.physical_shred")
        if kind in {"both", "magical"}:
            tags.append("effect.magical_shred")
        self._emit("status.applied", mechanic_id, source_id, target_id, tags,
                   amount={"shred_kind": kind, "shred_percent": percent},
                   state_change={"field": "defenses", "before": list(before), "after": list(after)},
                   duration={"value": turns, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": turns},
                   caused_by=caused_by, effect_instance_id=instance_id)
        return instance_id

    def apply_attack_boost(self, target_id: str, percent: int, source_id: str,
                           *, maximum_stacks: int = 5) -> None:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_attack_boost_fast(self, target_id, percent, source_id, maximum_stacks=maximum_stacks)
        percent = round_percent(percent)
        target = self.units[target_id]
        if percent <= 0 or maximum_stacks < 1 or not target.alive:
            raise ValueError("Attack Boost requires a living target and positive values")
        before = target.attack_boost_percent
        target.attack_boost_percent = min(percent * maximum_stacks, before + percent)
        self._emit("status.applied", "status.attack_boost", source_id, target_id,
                   ["domain.status", "effect.buff", "effect.attack_boost"],
                   amount={"percent": percent, "total_percent": target.attack_boost_percent,
                           "permanent": True, "maximum_stacks": maximum_stacks},
                   state_change={"field": "attack_boost_percent", "before": before,
                                 "after": target.attack_boost_percent})

    def apply_bleed(self, target_id: str, source_id: str, *, maximum_stacks: int = 10) -> bool:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_bleed_fast(self, target_id, source_id, maximum_stacks=maximum_stacks)
        target = self.units[target_id]
        if maximum_stacks < 1:
            raise ValueError("Bleed stack cap must be positive")
        if not target.alive or len(target.bleed_stacks) >= maximum_stacks:
            return False
        before = len(target.bleed_stacks)
        instance = self._emit("status.applied", "status.bleed", source_id, target_id,
                              ["domain.status", "effect.dot"],
                              amount={"percent": 2, "stacks": before + 1},
                              state_change={"field": "bleed_stacks", "before": before, "after": before + 1})
        target.bleed_stacks.append({"source_id": source_id, "instance_id": instance})
        return True

    def _critical_multiplier(self, source_id: str) -> Fraction:
        if self._fast_state and _cy_state and isinstance(self.units.get(source_id), _FastUnitState):
            return _cy_state.critical_multiplier_fast(self, source_id)
        source = self.units.get(source_id)
        strength = source.spec.sharpness_strength if source else 0
        if strength not in (50, 100) or "rune.sharpness" in source.spec.disabled_mechanics:
            return _critical_multiplier_for(0, 0)
        return _critical_multiplier_for(strength, RUNE_TUNING["sharpness"]["critical_damage"])

    def _critical_damage(self, source_id: str, amount: int) -> tuple[int, bool]:
        """Roll once for each original damage instance, before Shield absorption."""
        if self._fast_state and _cy_state and isinstance(self.units.get(source_id), _FastUnitState):
            return _cy_state.critical_damage_fast(self, source_id, amount)
        source = self.units.get(source_id)
        if source is None or amount <= 0:
            return amount, False
        chance = self._critical_chance(source)
        critical = chance >= 100 or (chance > 0 and self.critical_rng.randint(1, 400) <= round(chance * 4))
        if not critical:
            return amount, False
        multiplier = self._critical_multiplier(source_id)
        return round_ratio(amount * multiplier.numerator, multiplier.denominator), True

    def _fixed_hp_damage(self, target: UnitState, amount: int, source_id: str,
                         mechanic_id: str, *, caused_by: list[str] | None = None,
                         amount_extra: dict[str, Any] | None = None,
                         distributed: bool = False, reaction: bool = False) -> int:
        if self._fast_state and _cy_state and isinstance(target, _FastUnitState):
            return _cy_state.fixed_hp_damage_fast(self, target, amount, source_id, mechanic_id, caused_by=caused_by, amount_extra=amount_extra, distributed=distributed, reaction=reaction)
        """Resolve fixed True damage, including Vulnerability and Fortified."""
        if not target.alive:
            return 0
        after_vulnerability = round_ratio(amount * (100 + target.vulnerability_percent), 100)
        fortified = min(50, target.fortified_percent)
        final = round_ratio(after_vulnerability * (100 - fortified), 100)
        critical = False
        if mechanic_id == "status.bleed":
            final, critical = self._critical_damage(source_id, final)
        before = target.current_hp
        remaining = self._absorb_shields(target, final, (caused_by or ["system"])[0])
        applied = min(before, remaining)
        target.current_hp -= applied
        if not target.current_hp:
            if target.spec.side == "ally":
                target.downed = True
            else:
                target.removed = True
        context = (["target.aoe", "distribution.distributed", "trigger.reaction"] if distributed
                   else ["trigger.reaction"] if reaction else [])
        self._emit("health.damage", mechanic_id, source_id, target.spec.unit_id,
                   ["domain.health", "effect.damage", "damage.true", "metric.hp_loss",
                    f"target.{target.spec.side}", *(["effect.critical"] if critical else []), *context],
                   amount={"calculated": amount, "critical": critical,
                           "critical_multiplier": str(float(self._critical_multiplier(source_id))) if critical else "1.0",
                           "after_defense": amount, "applied": applied,
                           "final_before_hp_cap": final, "overkill": remaining - applied,
                           "shield_absorbed": final - remaining,
                           "fortified_percent": fortified, "unit": "HP", **(amount_extra or {})},
                   state_change={"field": "current_hp", "before": before, "after": target.current_hp},
                   caused_by=caused_by, damage_type="true",
                   target_shape="aoe" if distributed else None,
                   damage_distribution="distributed" if distributed else None)
        if not target.current_hp:
            self._emit("unit.knocked_out" if target.downed else "unit.removed", mechanic_id,
                       source_id, target.spec.unit_id, ["domain.health", "effect.knockout"])
            self._remove_source_taunts(target)
        return applied

    def apply_echo(self, source_id: str, damage_event_ids: list[str], percent: int) -> None:
        """Echo one completed attack's actual HP loss to all living opponents."""
        if self._fast_state and _cy_state and isinstance(self.units.get(source_id), _FastUnitState):
            return _cy_state.apply_echo_fast(self, source_id, damage_event_ids, percent)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Percentage must be nonnegative")
        source = self.units[source_id]
        if not damage_event_ids or len(set(damage_event_ids)) != len(damage_event_ids):
            raise ValueError("Echo requires unique damage events from one attack")
        def event_by_id(uid):
            try:
                index = int(uid.removeprefix("evt_")) - 1
                event = self._event_log[index] if 0 <= index < len(self._event_log) else None
                return event if event and event["event_id"] == uid else None
            except (ValueError, TypeError, AttributeError):
                return None

        hits = [event_by_id(uid) for uid in damage_event_ids]
        opposing_side = "enemy" if source.spec.side == "ally" else "ally"
        if any(hit is None or hit["event_type"] != "health.damage"
               or hit["target_id"] not in self.units
               or self.units[hit["target_id"]].spec.side != opposing_side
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
        all_hits = {event["event_id"] for event in self._event_log[action_index + 1:]
                    if event["event_type"] == "health.damage"
                    and event["caused_by"] == [action_id]
                    and event["target_id"] in self.units
                    and self.units[event["target_id"]].spec.side == opposing_side
                    and "trigger.reaction" not in event["tags"]}
        if set(damage_event_ids) != all_hits:
            raise ValueError("Echo requires all opposing targets from the attack")
        total_lost = sum(hit["amount"]["applied"] for hit in hits)
        total_echo = round_ratio(total_lost * percent, 100)
        recipients = [self.units[uid] for uid in self._living_ids(opposing_side)]
        if not recipients or total_echo == 0:
            return
        echo_id = self._emit(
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
            echo_lost += self._fixed_hp_damage(
                target, share, source_id, "mechanic.echo", caused_by=[echo_id],
                distributed=True,
                amount_extra={"echo_percent": percent, "source_hp_lost": total_lost,
                              "echo_pool": total_echo})
        self._siphon(source, echo_lost, echo_id)

    def apply_recoil(self, target_id: str, percent: int, source_id: str,
                     *, caused_by: list[str] | None = None) -> int:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_recoil_fast(self, target_id, percent, source_id, caused_by=caused_by)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Recoil percentage cannot be negative")
        target = self.units[target_id]
        amount = round_ratio(target.spec.stats.hp * percent, 100)
        return self._fixed_hp_damage(target, amount, source_id, "toll.recoil", caused_by=caused_by)

    def _tick_bleed(self, target: UnitState) -> None:
        if self._fast_state and _tick_bleed_fast and _tick_bleed_fast(self, target):
            return
        if not target.bleed_stacks:
            return
        before = len(target.bleed_stacks)
        stack = target.bleed_stacks.pop(0)
        tick = self._emit("status.ticked", "status.bleed", target.spec.unit_id, target.spec.unit_id,
                          ["domain.status", "effect.dot", "trigger.turn_start"],
                          amount={"remaining": before - 1, "percent": 2},
                          state_change={"field": "bleed_stacks", "before": before, "after": before - 1},
                          caused_by=[stack["instance_id"]])
        amount = round_ratio(target.spec.stats.hp * 2, 100)
        lost = self._fixed_hp_damage(target, amount, stack["source_id"], "status.bleed", caused_by=[tick])
        source = self.units.get(stack["source_id"])
        if source is not None:
            self._siphon(source, lost, tick)

    def apply_slow(self, target_id: str, percent: int, turns: int, source_id: str,
                   mechanic_id: str, *, caused_by: list[str] | None = None) -> None:
        """Slow sources add together and refresh independently on reapplication."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_slow_fast(self, target_id, percent, turns, source_id, mechanic_id, caused_by=caused_by)
        percent = round_percent(percent)
        if percent < 0 or turns < 1:
            raise ValueError("Slow requires a nonnegative percentage and positive duration")
        target = self.units[target_id]
        if not target.alive:
            return
        target.slows = [e for e in target.slows
                        if (e["source_id"], e["mechanic_id"]) != (source_id, mechanic_id)]
        target.slows.append({"source_id": source_id, "mechanic_id": mechanic_id,
                             "percent": percent, "remaining_turns": turns})
        self._emit("status.applied", mechanic_id, source_id, target_id,
                   ["domain.status", "effect.debuff", "effect.slow"],
                   amount={"percent": percent}, duration={"value": turns, "unit": "target_turns",
                                                          "remaining": turns}, caused_by=caused_by)

    def _end_slow(self, unit: UnitState) -> None:
        if self._fast_state and _end_slow_fast and _end_slow_fast(self, unit):
            return
        for effect in list(unit.slows):
            effect["remaining_turns"] -= 1
            self._emit("status.ticked", effect["mechanic_id"], effect["source_id"],
                       unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                       amount={"remaining": effect["remaining_turns"], "unit": "target_turns"})
            if effect["remaining_turns"] == 0:
                unit.slows.remove(effect)
                self._emit("status.expired", effect["mechanic_id"], effect["source_id"],
                           unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                           amount={"reason": "duration_elapsed"})

    def heal_flat(self, target_id: str, amount: int, source_id: str, mechanic_id: str,
                  *, caused_by: list[str] | None = None) -> int:
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.heal_flat_fast(self, target_id, amount, source_id, mechanic_id, caused_by=caused_by)
        if amount < 0:
            raise ValueError("Healing cannot be negative")
        target = self.units[target_id]
        if not target.alive:
            return 0
        before = target.current_hp
        applied = min(amount, max(0, target.spec.stats.hp - before))
        target.current_hp += applied
        self._emit("health.heal", mechanic_id, source_id, target_id,
                   ["domain.health", "effect.heal", "metric.hp_restored"],
                   amount={"requested": amount, "applied": applied,
                           "unapplied": amount - applied, "unit": "HP"},
                   state_change={"field": "current_hp", "before": before,
                                 "after": target.current_hp}, caused_by=caused_by)
        return applied

    def heal(self, target_id: str, percent: int, source_id: str) -> int:
        """Heal a living unit by a percent of max HP, capped at max HP."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.heal_fast(self, target_id, percent, source_id)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Heal percentage cannot be negative")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Downed or removed units cannot be healed")
        requested = round_ratio(target.spec.stats.hp * percent, 100)
        before = target.current_hp
        applied = min(requested, max(0, target.spec.stats.hp - before))
        target.current_hp += applied
        self._emit("health.heal", source_id, source_id, target_id,
                   ["domain.health", "effect.heal", "metric.hp_restored"],
                   amount={"requested": requested, "applied": applied,
                           "unapplied": requested - applied, "unit": "HP"},
                   state_change={"field": "current_hp", "before": before,
                                 "after": target.current_hp})
        return applied

    def overheal(self, target_id: str, percent: int, source_id: str) -> tuple[int, int]:
        """Fill missing HP, then add any surplus above max HP."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.overheal_fast(self, target_id, percent, source_id)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Overheal percentage cannot be negative")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Downed or removed units cannot be Overhealed")
        maximum = target.spec.stats.hp
        if target.current_hp > maximum:
            raise ValueError("Overheal can only be applied at or below maximum HP")
        requested = round_ratio(maximum * percent, 100)
        before = target.current_hp
        hp_filled = min(requested, maximum - before)
        overheal_added = requested - hp_filled
        target.current_hp += requested
        self._emit("health.overheal", source_id, source_id, target_id,
                   ["domain.health", "effect.overheal", "metric.hp_restored",
                    "metric.overheal_added"],
                   amount={"requested": requested, "hp_filled": hp_filled,
                           "overheal_added": overheal_added, "unit": "HP"},
                   state_change={"field": "current_hp", "before": before,
                                 "after": target.current_hp})
        return hp_filled, overheal_added

    def revive(self, target_id: str, percent: int, source_id: str) -> int:
        """Revive a downed ally at a percent of max HP."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.revive_fast(self, target_id, percent, source_id)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Revive percentage cannot be negative")
        target = self.units[target_id]
        if target.spec.side != "ally" or not target.downed:
            raise ValueError("Only a downed ally can be revived")
        restored = round_ratio(target.spec.stats.hp * percent, 100)
        if restored <= 0:
            raise ValueError("Revive must restore at least 1 HP")
        before = target.current_hp
        target.current_hp = restored
        target.downed = False
        action_id = self._emit("health.revive_restore", source_id, source_id, target_id,
                               ["domain.health", "effect.revival", "metric.hp_restored"],
                               amount={"requested": restored,
                                       "overheal_added": max(0, restored - target.spec.stats.hp),
                                       "unit": "HP"},
                               state_change={"field": "current_hp", "before": before,
                                             "after": target.current_hp})
        self._emit("unit.revived", source_id, source_id, target_id,
                   ["domain.health", "effect.revival", "metric.units_revived"],
                   caused_by=[action_id])
        return restored

    def vitality(self, target_id: str, percent: int, source_id: str) -> tuple[int, int]:
        """Increase max HP while preserving the current-to-max HP ratio."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.vitality_fast(self, target_id, percent, source_id)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Vitality percentage cannot be negative")
        target = self.units[target_id]
        if target.removed:
            raise ValueError("Removed enemies cannot receive Vitality")
        old_max = target.spec.stats.hp
        new_max = round_ratio(old_max * (100 + percent), 100)
        return self._set_max_hp(target, new_max, source_id, percent)

    def _set_max_hp(self, target: UnitState, new_max: int, source_id: str,
                    percent: int) -> tuple[int, int]:
        if self._fast_state and _cy_state and isinstance(target, _FastUnitState):
            return _cy_state.set_max_hp_fast(self, target, new_max, source_id, percent)
        old_max = target.spec.stats.hp
        target_id = target.spec.unit_id
        if new_max <= old_max:
            if new_max == old_max:
                return old_max, target.current_hp
        before_current = target.current_hp
        new_current = (0 if target.downed else
                       round_ratio(before_current * new_max, old_max))
        target.spec = replace(target.spec, stats=replace(target.spec.stats, hp=new_max))
        target.current_hp = new_current
        event_id = self._emit("health.max_changed", source_id, source_id, target_id,
                              ["domain.health", "effect.vitality"],
                              amount={"percent": percent, "unit": "HP"},
                              state_change={"field": "max_hp", "before": old_max,
                                            "after": new_max})
        self._emit("health.current_changed", source_id, source_id, target_id,
                   ["domain.health", "effect.vitality"],
                   amount={"reason": "preserve_hp_ratio", "unit": "HP"},
                   state_change={"field": "current_hp", "before": before_current,
                                 "after": new_current}, caused_by=[event_id])
        return new_max, new_current

    def _shadow_cast_bonus(self, actor: UnitState) -> int:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.shadow_cast_bonus_fast(self, actor)
        if actor.spec.side != "ally" or not self._shadow_cast_sources:
            return 0
        return CHARACTER_TUNING["shade"]["proc_boost"] * sum(
            source.alive for source in self._shadow_cast_sources)

    def _critical_chance(self, actor: UnitState) -> int | float:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.critical_chance_fast(self, actor)
        chance = actor.effective_critical_chance
        bonus = self._shadow_cast_bonus(actor)
        return _scaled_percent(chance, 100 + bonus) if bonus else chance

    def _proc_chance(self, actor: UnitState, chance: int | float) -> int | float:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.proc_chance_fast(self, actor, chance)
        bonus = self._shadow_cast_bonus(actor)
        return min(100, _scaled_percent(chance, 100 + bonus))

    def _tsunade_roll(self, actor: UnitState, mechanic: str, chance: int,
                      target_id: str | None = None) -> tuple[bool, str]:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.tsunade_roll_fast(self, actor, mechanic, chance, target_id)
        chance = self._proc_chance(actor, chance)
        roll, success = roll_percent(self.mechanic_rng, chance)
        event = self._emit("chance.rolled", mechanic, actor.spec.unit_id, target_id,
                           ["domain.random"], amount={"chance_percent": chance,
                           "roll": roll, "success": success})
        return success, event

    def _momentum(self, unit: UnitState, count: int, cause: str, reason: str,
                  *, percent: int = 20) -> None:
        if self._fast_state and _cy_state and isinstance(unit, _FastUnitState):
            return _cy_state.momentum_fast(self, unit, count, cause, reason, percent=percent)
        if (not unit.alive or count <= 0
                or "tsunade.momentum" in unit.spec.disabled_mechanics):
            return
        before = unit.action_progress
        advance = percent * count
        unit.action_progress += Fraction(advance, 100)
        self._emit("turn.progress_changed", "tsunade.momentum", unit.spec.unit_id,
                   unit.spec.unit_id, ["domain.turn_order", "effect.action_advance", "target.self"],
                   amount={"action_advance_percent": advance, "entity_count": count, "reason": reason},
                   state_change={"field": "action_progress", "before": str(before),
                                 "after": str(unit.action_progress)}, caused_by=[cause])
        if before < 1 <= unit.action_progress:
            self._emit("turn.ready", "tsunade.momentum", unit.spec.unit_id, unit.spec.unit_id,
                       ["domain.turn_order", "trigger.action_advance"],
                       amount={"action_progress": str(unit.action_progress)}, caused_by=[cause])

    def _tsunade_boost(self, actor: UnitState, cause: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.tsunade_boost_fast(self, actor, cause)
        if not actor.alive:
            return
        if len(actor.timed_attack_boosts) >= 2:
            for boost in actor.timed_attack_boosts:
                before = boost.remaining_turns
                boost.remaining_turns = 2
                boost.applied_turn = self.turn_counter if self.active_actor_id == actor.spec.unit_id else -1
                self._emit("status.refreshed", "tsunade.thrash.attack_boost",
                           actor.spec.unit_id, actor.spec.unit_id,
                           ["domain.status", "effect.buff", "effect.attack_boost"],
                           amount={"percent": CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2},
                           state_change={"field": "attack_boost_duration", "before": before, "after": 2},
                           duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
                           caused_by=[cause], effect_instance_id=boost.instance_id)
            return
        instance = f"evt_{self.sequence + 1:05d}"
        before = actor.effective_attack
        actor.timed_attack_boosts.append(TimedAttackBoostState(
            CHARACTER_TUNING["tsunade"]["attack_boost"], 2, instance, actor.spec.unit_id,
            self.turn_counter if self.active_actor_id == actor.spec.unit_id else -1))
        self._emit("status.applied", "tsunade.thrash.attack_boost", actor.spec.unit_id,
                   actor.spec.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
                   amount={"percent": CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2}, state_change={"field": "effective_attack",
                   "before": before, "after": actor.effective_attack},
                   duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end",
                             "remaining": 2}, caused_by=[cause], effect_instance_id=instance)

    def _tick_timed_attack_boosts(self, unit: UnitState) -> None:
        if self._fast_state and _tick_timed_attack_boosts_fast and _tick_timed_attack_boosts_fast(self, unit):
            return
        for boost in list(unit.timed_attack_boosts):
            if boost.applied_turn == self.turn_counter:
                continue
            boost.remaining_turns -= 1
            if boost.remaining_turns == 0:
                before = unit.effective_attack
                unit.timed_attack_boosts.remove(boost)
                self._emit("status.expired", "tsunade.thrash.attack_boost", boost.source_id,
                           unit.spec.unit_id, ["domain.status", "effect.attack_boost"],
                           amount={"reason": "duration_elapsed"},
                           state_change={"field": "effective_attack", "before": before,
                                         "after": unit.effective_attack},
                           duration={"value": 2, "unit": "target_turns", "remaining": 0},
                           effect_instance_id=boost.instance_id)

    def _dylan_critical_boost(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.dylan_critical_boost_fast(self, actor)
        tuning = CHARACTER_TUNING["dylan"]
        turns = tuning["critical_turns"]
        for boost in actor.timed_critical_boosts:
            boost.remaining_turns = turns
            boost.applied_turn = self.turn_counter
        if len(actor.timed_critical_boosts) >= tuning["critical_max_stacks"]:
            for boost in actor.timed_critical_boosts:
                self._emit("status.refreshed", "dylan.basic_attack.critical_boost",
                           actor.spec.unit_id, actor.spec.unit_id,
                           ["domain.status", "effect.buff", "stat.critical_chance"],
                           amount={"duration": turns}, effect_instance_id=boost.instance_id)
            return
        before = actor.effective_critical_chance
        instance = f"evt_{self.sequence + 1:05d}"
        actor.timed_critical_boosts.append(TimedCriticalBoostState(turns, instance, self.turn_counter))
        self._emit("status.applied", "dylan.basic_attack.critical_boost",
                   actor.spec.unit_id, actor.spec.unit_id,
                   ["domain.status", "effect.buff", "stat.critical_chance"],
                   amount={"relative_percent": tuning["critical_boost"], "maximum_stacks": tuning["critical_max_stacks"]},
                   state_change={"field": "critical_chance", "before": before, "after": actor.effective_critical_chance},
                   duration={"value": turns, "unit": "target_turns", "tick_at": "turn_end", "remaining": turns},
                   effect_instance_id=instance)

    def _tick_critical_boosts(self, unit: UnitState) -> None:
        if self._fast_state and _tick_critical_boosts_fast and _tick_critical_boosts_fast(self, unit):
            return
        for boost in list(unit.timed_critical_boosts):
            if boost.applied_turn == self.turn_counter:
                continue
            boost.remaining_turns -= 1
            if not boost.remaining_turns:
                unit.timed_critical_boosts.remove(boost)
                self._emit("status.expired", "dylan.basic_attack.critical_boost",
                           unit.spec.unit_id, unit.spec.unit_id,
                           ["domain.status", "effect.buff", "stat.critical_chance"],
                           amount={"reason": "duration_elapsed"}, effect_instance_id=boost.instance_id)

    def _lily_amplify(self, actor: UnitState, cause: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.lily_amplify_fast(self, actor, cause)
        if not actor.alive:
            return
        refreshed = actor.magical_amplification_turns > 0
        instance = actor.magical_amplification_instance if refreshed else f"evt_{self.sequence + 1:05d}"
        actor.magical_amplification_turns = 2
        actor.magical_amplification_applied_turn = (
            self.turn_counter if self.active_actor_id == actor.spec.unit_id else -1)
        actor.magical_amplification_instance = instance
        self._emit("status.refreshed" if refreshed else "status.applied",
                   "lily.primordial_energy.amplification", actor.spec.unit_id, actor.spec.unit_id,
                   ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
                   amount={"percent": 25, "damage_type": "magical"},
                   duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
                   caused_by=[cause], effect_instance_id=instance)
        for uid in self._living_ids(actor.spec.side):
            if uid == actor.spec.unit_id:
                continue
            ally = self.units[uid]
            existing = next((s for s in ally.next_magical_amplification_sources
                             if s["source_id"] == actor.spec.unit_id), None)
            if existing:
                ally.next_magical_amplification_sources.remove(existing)
            event = self._emit("status.refreshed" if existing else "status.applied",
                               "lily.primordial_energy.ally_amplification",
                               actor.spec.unit_id, uid,
                               ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
                               amount={"percent": 25, "damage_type": "magical", "uses": 1},
                               caused_by=[cause])
            ally.next_magical_amplification_sources.append(
                {"source_id": actor.spec.unit_id, "percent": 25, "instance_id": event})

    def _tick_lily_amplification(self, unit: UnitState) -> None:
        if self._fast_state and _tick_lily_amplification_fast and _tick_lily_amplification_fast(self, unit):
            return
        if (not unit.magical_amplification_turns
                or unit.magical_amplification_applied_turn == self.turn_counter):
            return
        unit.magical_amplification_turns -= 1
        if not unit.magical_amplification_turns:
            self._emit("status.expired", "lily.primordial_energy.amplification",
                       unit.spec.unit_id, unit.spec.unit_id,
                       ["domain.status", "effect.buff", "effect.amplification"],
                       amount={"reason": "duration_elapsed"},
                       effect_instance_id=unit.magical_amplification_instance)
            unit.magical_amplification_instance = None

    def _end_blood_effects(self, unit: UnitState) -> None:
        if self._fast_state and _end_blood_effects_fast and _end_blood_effects_fast(self, unit):
            return
        if unit.desolated_prison_turns and unit.desolated_prison_applied_turn != self.turn_counter:
            unit.desolated_prison_turns -= 1
            if not unit.desolated_prison_turns:
                self._emit("status.expired", "shade.desolated_prison", unit.spec.unit_id, unit.spec.unit_id,
                           ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
        self._tick_blood_pact(unit)
        self._tick_prismatic_field(unit)
        self._tick_lily_amplification(unit)
        self._tick_timed_attack_boosts(unit)
        self._tick_critical_boosts(unit)
        self._tick_taunts(unit)
        self._tick_reflect(unit)

    def ready_turns(self) -> list[str]:
        """Advance the exact speed timeline and return all tied ready units."""
        if self._fast_state and _cy_state:
            result = _cy_state.ready_turns_fast(self)
            if result is not NotImplemented:
                return result
        if self.active_actor_id is not None:
            raise ValueError("End the active turn before requesting the next one")
        while True:
            ready = [uid for uid, unit in self.units.items()
                     if unit.alive and unit.action_progress.numerator >= unit.action_progress.denominator]
            if ready:
                return ready
            moving = [(uid, unit, unit.effective_speed) for uid, unit in self.units.items()
                      if unit.alive]
            if not moving:
                raise RuntimeError("No active unit has positive Speed")
            state = tuple((speed, unit.action_progress) for _, unit, speed in moving)
            time_to_ready, progress = _advance_timeline(self.cycle_value, state)
            old_time = self.elapsed_cycles
            new_time = old_time + time_to_ready
            newly_ready = []
            for (uid, unit, _), value in zip(moving, progress):
                if unit.action_progress < 1 <= value:
                    newly_ready.append((uid, value))
                unit.action_progress = value
            for uid, value in newly_ready:
                if self.minimal_events and self.compact_events:
                    self._omit_event()
                    continue
                self._emit("turn.ready", "system.turn", uid, uid,
                           ["domain.turn_order", "trigger.action"],
                           amount=(None if self.minimal_events else
                                   {"action_progress": f"{value.numerator}/{value.denominator}"}))
            first_boundary = old_time.numerator // old_time.denominator + 1
            last_boundary = new_time.numerator // new_time.denominator
            for boundary in range(first_boundary, last_boundary + 1):
                self.elapsed_cycles = Fraction(boundary)
                if self.minimal_events and self.compact_events:
                    self._omit_event()
                    self._omit_event()
                    continue
                self._emit("cycle.ended", "system.cycle", None, None,
                           ["domain.turn_order", "trigger.cycle_end"],
                           amount={"cycle_number": boundary}, cycle_number=boundary)
                self._emit("cycle.started", "system.cycle", None, None,
                           ["domain.turn_order", "trigger.cycle_start"],
                           amount={"cycle_number": boundary + 1}, cycle_number=boundary + 1)
            self.elapsed_cycles = new_time

    def start_turn(self, unit_id: str) -> bool:
        if self._fast_state and _cy_state and isinstance(self.units.get(unit_id), _FastUnitState):
            return _cy_state.start_turn_fast(self, unit_id)
        unit = self.units.get(unit_id)
        if not (self.active_actor_id is None and unit and unit.alive
                and unit.action_progress.numerator >= unit.action_progress.denominator):
            ready = self.ready_turns()
            if unit_id not in ready:
                raise ValueError(f"{unit_id} is not ready; ready units: {ready}")
        unit = self.units[unit_id]
        self.turn_counter += 1
        self._tick_marks(unit)
        self._tick_bleed(unit)
        if unit.alive:
            self._tick_radiant_glow(unit)
        if not unit.alive:
            unit.action_progress -= 1
            self._emit("turn.ended", "status.bleed", unit_id, unit_id,
                       ["domain.turn_order", "trigger.turn_start"],
                       amount={"skipped": 1, "reason": "defeated_by_dot"})
            return False
        if unit.spec.character == "angel" and "angel.hydration" not in unit.spec.disabled_mechanics:
            tuning = CHARACTER_TUNING["angel"]
            percent = tuning["empowered_hydration"] if unit.empowered_hydration_turns else tuning["hydration"]
            amount = round_ratio(unit.spec.stats.hp * percent, 100)
            self.heal_flat(unit_id, amount, unit_id, "angel.hydration")
            if unit.empowered_hydration_turns:
                unit.empowered_hydration_turns -= 1
                self._emit("status.ticked", "angel.hydration.empowered", unit_id, unit_id,
                           ["domain.status", "effect.buff", "trigger.turn_start"],
                           amount={"remaining": unit.empowered_hydration_turns, "unit": "angel_turns"})
                if not unit.empowered_hydration_turns:
                    self._emit("status.expired", "angel.hydration.empowered", unit_id, unit_id,
                               ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
        if unit.stunned_turns:
            before = unit.stunned_turns
            unit.stunned_turns -= 1
            unit.action_progress -= 1
            self._emit("status.ticked", "status.stun", unit_id, unit_id,
                       ["domain.status", "effect.debuff", "effect.control", "trigger.turn_start"],
                       amount={"remaining": unit.stunned_turns, "unit": "target_turns"},
                       state_change={"field": "stunned_turns", "before": before,
                                     "after": unit.stunned_turns},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": unit.stunned_turns},
                       effect_instance_id=unit.stun_instance_id)
            self._emit("turn.ended", "status.stun", unit_id, unit_id,
                       ["domain.turn_order", "effect.debuff", "effect.control", "trigger.turn_start"],
                       amount={"skipped": 1, "stun_remaining": unit.stunned_turns},
                       state_change={"field": "action_progress", "before": "1/1",
                                     "after": f"{unit.action_progress.numerator}/{unit.action_progress.denominator}"})
            if unit.stunned_turns == 0:
                self._emit("status.expired", "status.stun", unit_id, unit_id,
                           ["domain.status", "effect.debuff", "effect.control"],
                           amount={"reason": "duration_elapsed"},
                           duration={"value": before, "unit": "target_turns", "remaining": 0},
                           effect_instance_id=unit.stun_instance_id)
                unit.stun_instance_id = None
            self._end_blood_effects(unit)
            self._end_slow(unit)
            return False
        self.active_actor_id = unit_id
        if self.minimal_events and self.compact_events:
            turn_started_id = self._omit_event()
        else:
            turn_started_id = self._emit(
                "turn.started", "system.turn", unit_id, unit_id,
                ["domain.turn_order", "trigger.turn_start"],
                amount={"action_progress": f"{unit.action_progress.numerator}/{unit.action_progress.denominator}"})
        if unit.spec.character == "luna" and unit.meteor_shower_charges > 0:
            self._launch_meteor_shower_attack(
                unit, caused_by=[event_id for event_id in
                                 (unit.meteor_shower_instance_id, turn_started_id)
                                 if event_id is not None])
        return True

    def _tick_marks(self, target: UnitState) -> None:
        if not (self._fast_state and _tick_statuses_fast and _tick_statuses_fast(self, target)):
            for mark_id, remaining in list(target.marks.items()):
                after = remaining - 1
                instance_id = target.mark_instance_ids.get(mark_id)
                target.marks[mark_id] = after
                self._emit("status.ticked", f"status.{mark_id}", target.spec.unit_id,
                           target.spec.unit_id,
                           ["domain.status", "effect.mark", "trigger.turn_start"],
                           amount={"remaining": after, "unit": "target_turns"},
                           state_change={"field": f"marks.{mark_id}", "before": remaining,
                                         "after": after},
                           duration={"value": remaining, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": after},
                           effect_instance_id=instance_id)
                if after <= 0:
                    del target.marks[mark_id]
                    target.mark_instance_ids.pop(mark_id, None)
                    if mark_id == "ricochet":
                        target.ricochet_owner_id = None
                    self._emit("status.expired", f"status.{mark_id}", target.spec.unit_id,
                               target.spec.unit_id, ["domain.status", "effect.mark"],
                               amount={"reason": "duration_elapsed"},
                               duration={"value": remaining, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": 0},
                               effect_instance_id=instance_id)
            for stack in list(target.exposed_stacks):
                before = stack.remaining_turns
                stack.remaining_turns -= 1
                self._emit("status.ticked", "luna.exposed", target.spec.unit_id,
                           target.spec.unit_id,
                           ["domain.status", "effect.mark", "trigger.turn_start"],
                           amount={"mark": "exposed", "remaining": stack.remaining_turns,
                                   "unit": "target_turns"},
                           duration={"value": before, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": stack.remaining_turns},
                           effect_instance_id=stack.mark_instance_id)
                if stack.remaining_turns <= 0:
                    target.exposed_stacks.remove(stack)
                    self._emit("status.expired", "luna.exposed", target.spec.unit_id,
                               target.spec.unit_id, ["domain.status", "effect.mark"],
                               amount={"mark": "exposed", "reason": "duration_elapsed"},
                               duration={"value": before, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": 0},
                               effect_instance_id=stack.mark_instance_id)
            for effect in list(target.shred_effects):
                before = effect.remaining_turns
                effect.remaining_turns -= 1
                tags = ["domain.status", "effect.debuff", "effect.shred"]
                if effect.kind in {"both", "physical"}:
                    tags.append("effect.physical_shred")
                if effect.kind in {"both", "magical"}:
                    tags.append("effect.magical_shred")
                self._emit("status.ticked", "status.shred", target.spec.unit_id,
                           target.spec.unit_id, [*tags, "trigger.turn_start"],
                           amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                                   "remaining": effect.remaining_turns},
                           duration={"value": before, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": effect.remaining_turns},
                           effect_instance_id=effect.instance_id)
                if effect.remaining_turns <= 0:
                    defenses_before = target.effective_defenses
                    target.shred_effects.remove(effect)
                    self._emit("status.expired", "status.shred", target.spec.unit_id,
                               target.spec.unit_id, tags,
                               amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                                       "reason": "duration_elapsed"},
                               state_change={"field": "defenses", "before": list(defenses_before),
                                             "after": list(target.effective_defenses)},
                               duration={"value": before, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": 0},
                               effect_instance_id=effect.instance_id)
            for effect in list(target.vulnerability_effects):
                before_vulnerability = target.vulnerability_percent
                before = effect.remaining_turns
                effect.remaining_turns -= 1
                self._emit("status.ticked", "status.vulnerability", target.spec.unit_id,
                           target.spec.unit_id,
                           ["domain.status", "effect.debuff", "trigger.turn_start"],
                           amount={"vulnerability_percent": effect.percent,
                                   "remaining": effect.remaining_turns,
                                   "unit": "target_turns"},
                           duration={"value": before, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": effect.remaining_turns},
                           effect_instance_id=effect.instance_id)
                if effect.remaining_turns <= 0:
                    target.vulnerability_effects.remove(effect)
                    self._emit("status.expired", "status.vulnerability", target.spec.unit_id,
                               target.spec.unit_id, ["domain.status", "effect.debuff"],
                               amount={"vulnerability_percent": effect.percent,
                                       "reason": "duration_elapsed"},
                               state_change={"field": "vulnerability_percent",
                                             "before": before_vulnerability,
                                             "after": target.vulnerability_percent},
                               duration={"value": before, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": 0},
                               effect_instance_id=effect.instance_id)

    def end_turn(self) -> None:
        if self._fast_state and _cy_state and isinstance(self.units.get(self.active_actor_id), _FastUnitState):
            return _cy_state.end_turn_fast(self)
        if self.active_actor_id is None:
            raise ValueError("No active turn")
        unit_id = self.active_actor_id
        unit = self.units[unit_id]
        before = unit.action_progress
        unit.action_progress -= 1
        self._end_blood_effects(unit)
        self._end_slow(unit)
        self.active_actor_id = None
        if self.minimal_events and self.compact_events:
            self._omit_event()
            return
        self._emit("turn.ended", "system.turn", unit_id, unit_id,
                   ["domain.turn_order", "trigger.turn_end"],
                   amount={"progress_spent": "1/1"},
                   state_change={"field": "action_progress",
                                 "before": f"{before.numerator}/{before.denominator}",
                                 "after": f"{unit.action_progress.numerator}/{unit.action_progress.denominator}"})

    def available_actions(self, actor_id: str) -> list[dict[str, Any]]:
        if self._fast_state and _cy_state and isinstance(self.units.get(actor_id), _FastUnitState):
            return _cy_state.available_actions_fast(self, actor_id)
        actor = self.units[actor_id]
        if not actor.alive or actor.stunned_turns:
            return []
        actions: list[dict[str, Any]] = []
        if self.active_actor_id == actor_id:
            if not (actor.spec.character == "shade" and actor.desolated_prison_turns):
                actions.append({"action": "basic", "targets": self._living_ids(self._opposing_side(actor))})
            if actor.spec.character == "shade":
                if actor.desolated_prison_turns or self.skill_points >= 1:
                    actions.append({"action": "eclipse", "skill_point_cost": 0 if actor.desolated_prison_turns else 1})
            elif actor.spec.character == "soul" and self.skill_points >= 1 and actor.enhance_stacks < 5:
                actions.append({"action": "enhance", "skill_point_cost": 1,
                                "consumes_turn": False})
            elif actor.spec.character == "dawn" and self.skill_points >= 1:
                targets = [uid for uid in self._living_ids("ally") if uid != actor_id]
                if targets:
                    actions.append({"action": "sponsor", "skill_point_cost": 1, "targets": targets})
            elif actor.spec.character == "dylan" and self.skill_points >= 1:
                actions.append({"action": "first_strike", "skill_point_cost": 1,
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "luna" and self.skill_points >= 1:
                actions.append({"action": "exposed", "skill_point_cost": 1,
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "lily" and self.skill_points >= 1:
                actions.append({"action": "arcane_acid", "skill_point_cost": 1,
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "tsunade" and self.skill_points >= 1:
                actions.append({"action": "body_slam", "skill_point_cost": 1,
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "logan" and self.skill_points >= 1 and self._can_blood_shield(actor):
                actions.append({"action": "blood_shield", "skill_point_cost": 1,
                                "hp_cost": round_ratio(actor.spec.stats.hp, 5)})
            elif actor.spec.character == "aurora" and (actor.cosmic_veil_stacks or self.skill_points >= 1):
                actions.append({"action": "radiant_glow", "skill_point_cost": 0 if actor.cosmic_veil_stacks else 1,
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "angel" and self.skill_points >= 1:
                actions.append({"action": "tidal_wave", "skill_point_cost": 1,
                                "mode": actor.tidal_wave_mode + 1,
                                "targets": self._living_ids("enemy")})
        if actor.energy >= actor.spec.ultimate_cost:
            if actor.spec.character == "shade":
                actions.append({"action": "desolated_prison"})
            elif actor.spec.character == "soul":
                actions.append({"action": "lethal_slash", "targets": self._living_ids("enemy")})
            elif actor.spec.character == "dawn":
                targets = [uid for uid in self._living_ids("ally") if uid != actor_id]
                if targets:
                    actions.append({"action": "investment_ultimate", "targets": targets})
            elif actor.spec.character == "dylan":
                actions.append({"action": "ambush", "targets": self._living_ids("enemy")})
            elif actor.spec.character == "luna":
                actions.append({"action": "meteor_shower",
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "lily":
                actions.append({"action": "primordial_energy", "targets": self._living_ids("enemy")})
            elif actor.spec.character == "tsunade":
                actions.append({"action": "thrash", "targets": self._living_ids("enemy")})
            elif actor.spec.character == "logan":
                actions.append({"action": "blood_thirst",
                                "targets": self._living_ids("enemy")})
            elif actor.spec.character == "aurora":
                actions.append({"action": "prismatic_field"})
            elif actor.spec.character == "angel":
                actions.append({"action": "monsoon_spring", "targets": [
                    uid for uid in self._living_ids("ally") if uid != actor_id]})
        return actions

    def act(self, actor_id: str, action: str, target_id: str | None = None) -> None:
        if self._fast_state and _cy_state and isinstance(self.units.get(actor_id), _FastUnitState):
            return _cy_state.act_fast(self, actor_id, action, target_id)
        actor = self.units[actor_id]
        if action in {"lethal_slash", "investment_ultimate", "ambush", "meteor_shower", "blood_thirst", "thrash", "primordial_energy", "monsoon_spring", "prismatic_field", "desolated_prison"}:
            expected = {"soul": "lethal_slash", "dawn": "investment_ultimate",
                        "dylan": "ambush", "luna": "meteor_shower",
                        "logan": "blood_thirst", "tsunade": "thrash", "lily": "primordial_energy",
                        "angel": "monsoon_spring", "aurora": "prismatic_field",
                        "shade": "desolated_prison"}.get(actor.spec.character)
            if action != expected:
                raise ValueError("Ultimate does not belong to this unit")
            self._ultimate(actor, target_id)
            return
        if self.active_actor_id != actor_id:
            raise ValueError("This action requires the actor's active turn")
        if not actor.alive or actor.stunned_turns:
            raise ValueError("A downed or stunned unit cannot act")
        if action == "basic":
            if actor.spec.character == "shade" and actor.desolated_prison_turns:
                raise ValueError("Shade cannot use a regular Basic while Desolated Prison is active")
            if actor.spec.side == "enemy":
                target_id = self.resolve_taunt(actor_id, target_id)
            self._basic(actor, target_id)
            self.end_turn()
        elif action == "eclipse" and actor.spec.character == "shade":
            self._shade_eclipse(actor)
            self.end_turn()
        elif action == "enhance" and actor.spec.character == "soul":
            self._enhance(actor)
        elif action == "sponsor" and actor.spec.character == "dawn":
            if target_id is None:
                raise ValueError("Sponsor requires an ally target")
            self._sponsor(actor, target_id)
            self.end_turn()
        elif action == "first_strike" and actor.spec.character == "dylan":
            if target_id is None:
                raise ValueError("First Strike requires an enemy target")
            self._first_strike(actor, target_id)
            self.end_turn()
        elif action == "exposed" and actor.spec.character == "luna":
            self._luna_exposed(actor)
            self.end_turn()
        elif action == "arcane_acid" and actor.spec.character == "lily":
            self._arcane_acid(actor)
            self.end_turn()
        elif action == "body_slam" and actor.spec.character == "tsunade":
            self._body_slam(actor, target_id)
            self.end_turn()
        elif action == "blood_shield" and actor.spec.character == "logan":
            self._blood_shield(actor)
            self.end_turn()
        elif action == "radiant_glow" and actor.spec.character == "aurora":
            self._radiant_glow(actor)
            self.end_turn()
        elif action == "tidal_wave" and actor.spec.character == "angel":
            self._tidal_wave(actor, target_id)
            self.end_turn()
        else:
            raise ValueError(f"Unknown or unavailable action: {action}")

    def _basic(self, actor: UnitState, target_id: str | None, *, caused_by=None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.basic_fast(self, actor, target_id, caused_by=caused_by)
        if actor.spec.character == "shade":
            self._shade_basic(actor, caused_by=caused_by)
        elif actor.spec.character == "soul":
            n = actor.enhance_stacks
            targets = self._soul_basic_targets(target_id)
            quarters = CHARACTER_TUNING["soul"]["basic_quarters"] * (1 + n)
            self._attack(actor, targets, "true", quarters,
                         mechanic_id="soul.basic_attack", distribution="full",
                         target_shape="single" if n < 3 else "blast" if n < 5 else "aoe")
            self._consume_basic_buff(actor)
            if n:
                self._emit("resource.changed", "soul.basic_attack", actor.spec.unit_id,
                           actor.spec.unit_id, ["domain.resource", "effect.buff"],
                           amount={"resource": "enhance_stacks", "spent": n},
                           state_change={"field": "enhance_stacks", "before": n, "after": 0})
            actor.enhance_stacks = 0
            actor.next_basic_amplification_percent = 0
            self._change_energy(actor, 10, "soul.basic_attack")
            self._change_sp(1, "soul.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "aurora":
            self._attack(actor, self._living_ids("enemy"), "true", CHARACTER_TUNING["aurora"]["basic_quarters"],
                         mechanic_id="aurora.basic_attack", distribution="full", target_shape="aoe")
            self._consume_basic_buff(actor)
            self._change_energy(actor, 10, "aurora.basic_attack")
            self._change_sp(1, "aurora.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "angel":
            targets = self._selected_targets(actor, "enemy", target_id)
            action = self._attack(actor, targets, "magical", CHARACTER_TUNING["angel"]["basic_quarters"],
                                  mechanic_id="angel.basic_attack", distribution="full", target_shape="single")
            self._consume_basic_buff(actor)
            if self.units[targets[0]].alive:
                self.apply_slow(targets[0], CHARACTER_TUNING["angel"]["slow"],
                                CHARACTER_TUNING["angel"]["slow_turns"], actor.spec.unit_id,
                                "angel.basic_attack.slow", caused_by=[action])
            self._change_energy(actor, 10, "angel.basic_attack")
            self._change_sp(1, "angel.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "dawn":
            target_ids = self._selected_targets(actor, "enemy", target_id)
            multiplier = CHARACTER_TUNING["dawn"]["basic_quarters"]
            self._attack(actor, target_ids, "magical", multiplier,
                         mechanic_id="dawn.basic_attack", distribution="full",
                         target_shape="single")
            self._consume_basic_buff(actor)
            self._change_energy(actor, CHARACTER_TUNING["dawn"]["basic_energy"], "dawn.basic_attack")
            self._change_sp(1, "dawn.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "dylan":
            targets = self._blast_targets(target_id)
            multiplier = CHARACTER_TUNING["dylan"]["basic_quarters"]
            self._attack(actor, targets, "physical", multiplier,
                         mechanic_id="dylan.basic_attack", distribution="full",
                         target_shape="blast")
            self._consume_basic_buff(actor)
            self._dylan_critical_boost(actor)
            self._change_energy(actor, 10, "dylan.basic_attack")
            self._change_sp(1, "dylan.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "lily":
            self._attack(actor, self._living_ids("enemy"), "magical", CHARACTER_TUNING["lily"]["basic_quarters"],
                         mechanic_id="lily.basic_attack", distribution="full", target_shape="aoe")
            self._consume_basic_buff(actor)
            self._change_energy(actor, 10, "lily.basic_attack")
            self._change_sp(1, "lily.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "tsunade":
            targets = self._selected_targets(actor, "enemy", target_id)
            self._attack(actor, targets, "physical", CHARACTER_TUNING["tsunade"]["basic_quarters"], mechanic_id="tsunade.basic_attack",
                         distribution="full", target_shape="single")
            self._consume_basic_buff(actor)
            target = self.units[targets[0]]
            if target.alive and not target.stunned_turns:
                success, event = self._tsunade_roll(actor, "tsunade.basic_attack.stun", CHARACTER_TUNING["tsunade"]["stun_chance"], targets[0])
                if success:
                    self.apply_stun(targets[0], 1, actor.spec.unit_id, caused_by=[event])
            self._change_energy(actor, 10, "tsunade.basic_attack")
            self._change_sp(1, "tsunade.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "logan":
            targets = self._blast_targets(target_id)
            self._attack(actor, targets, "magical", CHARACTER_TUNING["logan"]["basic_quarters"],
                         mechanic_id="logan.basic_attack", distribution="full",
                         target_shape="blast")
            self._consume_basic_buff(actor)
            self._change_energy(actor, 10, "logan.basic_attack")
            self._change_sp(1, "logan.basic_attack", actor.spec.unit_id)
        elif actor.spec.character == "luna":
            targets = self._living_ids("enemy")
            multiplier = CHARACTER_TUNING["luna"]["basic_quarters"]
            self._attack(actor, targets, "mixed", multiplier,
                         mechanic_id="luna.basic_attack", distribution="distributed",
                         target_shape="aoe")
            self._consume_basic_buff(actor)
            self._change_energy(actor, 10, "luna.basic_attack")
            self._change_sp(1, "luna.basic_attack", actor.spec.unit_id)
        else:
            target_ids = self._selected_targets(actor, self._opposing_side(actor), target_id)
            multiplier = actor.spec.basic_multiplier_quarters
            self._attack(actor, target_ids, actor.spec.basic_damage_type,
                         multiplier,
                         mechanic_id=f"{actor.spec.character}.basic_attack",
                         distribution="full", target_shape="single")
            self._consume_basic_buff(actor)
            self._change_energy(actor, 10, f"{actor.spec.character}.basic_attack")
            if actor.spec.side == "ally":
                self._change_sp(1, f"{actor.spec.character}.basic_attack", actor.spec.unit_id)

    def _arcane_acid(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.arcane_acid_fast(self, actor)
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        targets = self._living_ids("enemy")
        if not targets:
            raise ValueError("Arcane Acid requires a living enemy")
        self._change_sp(-1, "lily.arcane_acid", actor.spec.unit_id)
        action = self._attack(actor, targets, "magical", CHARACTER_TUNING["lily"]["skill_quarters"], mechanic_id="lily.arcane_acid",
                              distribution="full", target_shape="aoe")
        for uid in targets:
            if self.units[uid].alive:
                self.apply_shred(uid, CHARACTER_TUNING["lily"]["shred"], 2, actor.spec.unit_id, kind="magical",
                                 mechanic_id="lily.arcane_acid.shred", caused_by=[action])
        self._change_energy(actor, 20, "lily.arcane_acid")

    def _body_slam(self, actor: UnitState, target_id: str | None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.body_slam_fast(self, actor, target_id)
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        targets = self._blast_targets(target_id)
        self._change_sp(-1, "tsunade.body_slam", actor.spec.unit_id)
        attack = self._attack(actor, targets, "physical", CHARACTER_TUNING["tsunade"]["skill_quarters"], mechanic_id="tsunade.body_slam",
                              distribution="full", target_shape="blast")
        success, event = self._tsunade_roll(actor, "tsunade.body_slam.shred", CHARACTER_TUNING["tsunade"]["shred_chance"])
        if success:
            for uid in targets:
                target = self.units[uid]
                stacks = [e for e in target.shred_effects if e.source_id == actor.spec.unit_id
                          and e.stack_group == "tsunade.body_slam.shred"]
                if target.alive and len(stacks) >= 2:
                    for stack in stacks:
                        before = stack.remaining_turns
                        stack.remaining_turns = 2
                        self._emit("status.refreshed", "tsunade.body_slam.shred", actor.spec.unit_id, uid,
                                   ["domain.status", "effect.debuff", "effect.shred", "effect.physical_shred"],
                                   amount={"shred_kind": "physical", "shred_percent": CHARACTER_TUNING["tsunade"]["shred"], "maximum_stacks": 2},
                                   state_change={"field": "shred_duration", "before": before, "after": 2},
                                   duration={"value": 2, "unit": "target_turns", "tick_at": "turn_start", "remaining": 2},
                                   caused_by=[attack, event], effect_instance_id=stack.instance_id)
                elif target.alive:
                    self.apply_shred(uid, CHARACTER_TUNING["tsunade"]["shred"], 2, actor.spec.unit_id, kind="physical",
                                     mechanic_id="tsunade.body_slam.shred", caused_by=[attack, event],
                                     stack_group="tsunade.body_slam.shred")
        self._change_energy(actor, 20, "tsunade.body_slam")

    def _shade_basic(self, actor: UnitState, caused_by=None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.shade_basic_fast(self, actor, caused_by)
        targets = self._living_ids("enemy")
        if not targets:
            return
        tuning = CHARACTER_TUNING["shade"]
        action = self._attack(actor, targets, "mixed", tuning["basic_quarters"],
                              mechanic_id="shade.basic_attack", distribution="full",
                              target_shape="aoe", caused_by=caused_by)
        chance = self._proc_chance(actor, tuning["delay_chance"])
        roll, success = roll_percent(self.mechanic_rng, chance)
        event = self._emit("chance.rolled", "shade.shadow_cast.delay", actor.spec.unit_id, None,
                           ["domain.random"], amount={"chance_percent": chance, "roll": roll,
                           "success": success}, caused_by=[action])
        if success:
            for uid in targets:
                target = self.units[uid]
                if not target.alive:
                    continue
                before = target.action_progress
                target.action_progress -= Fraction(tuning["delay"], 100)
                self._emit("turn.progress_changed", "shade.basic_attack.delay", actor.spec.unit_id, uid,
                           ["domain.turn_order", "effect.action_delay"],
                           amount={"action_delay_percent": tuning["delay"]},
                           state_change={"field": "action_progress", "before": str(before),
                                         "after": str(target.action_progress)}, caused_by=[event])
        self._consume_basic_buff(actor)
        self._change_energy(actor, 10, "shade.basic_attack")
        self._change_sp(1, "shade.basic_attack", actor.spec.unit_id)

    def _shade_eclipse(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.shade_eclipse_fast(self, actor)
        cost = 0 if actor.desolated_prison_turns else 1
        if self.skill_points < cost:
            raise ValueError("Eclipse requires one Skill Point outside Desolated Prison")
        tuning = CHARACTER_TUNING["shade"]
        action = self._emit("action.resolved", "shade.eclipse", actor.spec.unit_id, None,
                            ["trigger.action", "effect.heal"], amount={"outcome": "applied"})
        if cost:
            self._change_sp(-cost, "shade.eclipse", actor.spec.unit_id)
        healing = round_ratio(actor.spec.stats.hp * tuning["heal"], 100)
        for uid in self._living_ids("ally"):
            self.heal_flat(uid, healing, actor.spec.unit_id, "shade.eclipse", caused_by=[action])
            self._change_energy(self.units[uid], tuning["party_energy"], "shade.eclipse",
                                actor.spec.unit_id, caused_by=[action])
        self._change_energy(actor, tuning["skill_energy"], "shade.eclipse", caused_by=[action])

    def _trigger_shade_desolated_prison(self, actor: UnitState, cause: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.trigger_shade_desolated_prison_fast(self, actor, cause)
        if actor.spec.side != "ally" or actor.spec.character == "shade":
            return
        for uid in self.formation["ally"]:
            shade = self.units[uid]
            if (shade.spec.character != "shade" or not shade.alive or shade.stunned_turns
                    or not shade.desolated_prison_turns or uid == actor.spec.unit_id):
                continue
            if shade.desolated_prison_trigger_turn != self.turn_counter:
                shade.desolated_prison_trigger_turn = self.turn_counter
                shade.desolated_prison_sources.clear()
            if actor.spec.unit_id in shade.desolated_prison_sources:
                continue
            shade.desolated_prison_sources.add(actor.spec.unit_id)
            self._basic(shade, None, caused_by=[cause])

    def _first_strike(self, actor: UnitState, target_id: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.first_strike_fast(self, actor, target_id)
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        if target_id not in self._living_ids("enemy"):
            raise ValueError("First Strike requires a living enemy target")
        target = self.units[target_id]
        multiplier_quarters = CHARACTER_TUNING["dylan"]["first_strike_marked_quarters" if target.marks.get("lethality", 0) else "first_strike_unmarked_quarters"]
        self._change_sp(-1, "dylan.first_strike", actor.spec.unit_id)
        self._attack(actor, [target_id], "physical", multiplier_quarters,
                     mechanic_id="dylan.first_strike", distribution="full",
                     target_shape="single")
        self._change_energy(actor, 20, "dylan.first_strike")

    def _luna_exposed(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.luna_exposed_fast(self, actor)
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        targets = self._living_ids("enemy")
        if not targets:
            raise ValueError("Exposed requires at least one living enemy")
        self._change_sp(-1, "luna.exposed", actor.spec.unit_id)
        action_id = self._attack(actor, targets, "mixed", CHARACTER_TUNING["luna"]["skill_quarters"],
                                 mechanic_id="luna.exposed", distribution="distributed",
                                 target_shape="aoe")
        for target_id in targets:
            target = self.units[target_id]
            if not target.alive:
                continue
            if len(target.exposed_stacks) < LUNA_EXPOSED_MAX_STACKS:
                before_stacks = len(target.exposed_stacks)
                mark_instance_id = f"evt_{self.sequence + 1:05d}"
                mark_instance_id = self._emit(
                    "status.applied", "luna.exposed", actor.spec.unit_id, target_id,
                    ["domain.status", "effect.mark", "target.enemy"],
                    amount={"mark": "exposed", "stack": before_stacks + 1,
                            "maximum_stacks": LUNA_EXPOSED_MAX_STACKS},
                    state_change={"field": "mark_stacks.exposed",
                                  "before": before_stacks,
                                  "after": before_stacks + 1},
                    caused_by=[action_id],
                    duration={"value": LUNA_EXPOSED_DURATION, "unit": "target_turns",
                              "tick_at": "turn_start", "remaining": LUNA_EXPOSED_DURATION},
                    effect_instance_id=mark_instance_id)
                vulnerability_instance_id = self.apply_vulnerability(
                    target_id, LUNA_EXPOSED_VULNERABILITY_PERCENT, LUNA_EXPOSED_DURATION, actor.spec.unit_id,
                    caused_by=[mark_instance_id], mechanic_id="luna.exposed_vulnerability")
                target.exposed_stacks.append(ExposedStackState(
                    remaining_turns=LUNA_EXPOSED_DURATION, mark_instance_id=mark_instance_id,
                    vulnerability_instance_id=vulnerability_instance_id))
            else:
                for stack in target.exposed_stacks:
                    before = stack.remaining_turns
                    vulnerability_effect = next(
                        effect for effect in target.vulnerability_effects
                        if effect.instance_id == stack.vulnerability_instance_id)
                    before_vulnerability_duration = vulnerability_effect.remaining_turns
                    stack.remaining_turns = LUNA_EXPOSED_DURATION
                    vulnerability_effect.remaining_turns = LUNA_EXPOSED_DURATION
                    self._emit("status.refreshed", "luna.exposed", actor.spec.unit_id,
                               target_id, ["domain.status", "effect.mark"],
                               amount={"mark": "exposed", "remaining": LUNA_EXPOSED_DURATION,
                                       "unit": "target_turns"},
                               state_change={"field": "mark_duration",
                                             "before": before, "after": LUNA_EXPOSED_DURATION},
                               caused_by=[action_id],
                               duration={"value": LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": LUNA_EXPOSED_DURATION},
                               effect_instance_id=stack.mark_instance_id)
                    self._emit("status.refreshed", "status.vulnerability",
                               actor.spec.unit_id, target_id,
                               ["domain.status", "effect.debuff"],
                               amount={"vulnerability_percent": vulnerability_effect.percent,
                                       "remaining": LUNA_EXPOSED_DURATION,
                                       "unit": "target_turns"},
                               state_change={"field": "vulnerability_duration",
                                             "before": before_vulnerability_duration,
                                             "after": LUNA_EXPOSED_DURATION},
                               caused_by=[action_id],
                               duration={"value": LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                         "tick_at": "turn_start", "remaining": LUNA_EXPOSED_DURATION},
                               effect_instance_id=stack.vulnerability_instance_id)
        self._change_energy(actor, 20, "luna.exposed")

    def apply_basic_amplification(self, target_id: str, percent: int, source_id: str,
                                  *, mechanic_id: str = "effect.amplification",
                                  caused_by: list[str] | None = None) -> None:
        """Add a source of Amplification to the target's next Basic Attack."""
        if self._fast_state and _cy_state and isinstance(self.units.get(target_id), _FastUnitState):
            return _cy_state.apply_basic_amplification_fast(self, target_id, percent, source_id, mechanic_id=mechanic_id, caused_by=caused_by)
        percent = round_percent(percent)
        if percent < 0:
            raise ValueError("Percentage must be nonnegative")
        target = self.units[target_id]
        if not target.alive:
            raise ValueError("Amplification requires a living target")
        before = target.next_basic_amplification_percent
        target.next_basic_amplification_percent += percent
        effect_id = self._emit(
            "status.applied", mechanic_id, source_id, target_id,
            ["domain.status", "effect.buff", "effect.amplification"],
            amount={"amplification_percent": percent, "uses": 1},
            state_change={"field": "next_basic_amplification_percent", "before": before,
                          "after": target.next_basic_amplification_percent},
            caused_by=caused_by)
        target.basic_amplification_sources.append(
            {"source_id": source_id, "percent": percent, "instance_id": effect_id})

    def _consume_basic_buff(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.consume_basic_buff_fast(self, actor)
        if actor.basic_amplification_sources:
            before = actor.next_basic_amplification_percent
            sources = list(actor.basic_amplification_sources)
            actor.next_basic_amplification_percent = 0
            actor.basic_amplification_sources.clear()
            self._emit("status.removed", "system.basic_amplification", actor.spec.unit_id,
                       actor.spec.unit_id, ["domain.status", "effect.buff", "effect.amplification"],
                       amount={"reason": "next_basic_attack_used"},
                       state_change={"field": "next_basic_amplification_percent", "before": before,
                                     "after": 0},
                       caused_by=[source["instance_id"] for source in sources])

    def _enhance(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.enhance_fast(self, actor)
        if actor.enhance_stacks >= 5:
            raise ValueError("Soul can have at most five Enhance stacks")
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        action_id = self._emit("action.resolved", "soul.enhance", actor.spec.unit_id,
                                actor.spec.unit_id, ["domain.resource", "effect.buff", "trigger.action"],
                                amount={"outcome": "applied"})
        self._change_sp(-1, "soul.enhance", actor.spec.unit_id)
        actor.enhance_stacks += 1
        self._emit("resource.changed", "soul.enhance", actor.spec.unit_id,
                   actor.spec.unit_id, ["domain.resource", "effect.buff"],
                   amount={"resource": "enhance_stacks", "gained": 1},
                   state_change={"enhance_stacks": actor.enhance_stacks},
                   caused_by=[action_id])
        self._change_energy(actor, 20, "soul.enhance", caused_by=[action_id])

    def _sponsor(self, actor: UnitState, target_id: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.sponsor_fast(self, actor, target_id)
        if self.skill_points < 1:
            raise ValueError("Not enough Skill Points")
        target = self.units[target_id]
        if target.spec.side != actor.spec.side or not target.alive or target is actor:
            raise ValueError("Sponsor must target another living ally")
        self._change_sp(-1, "dawn.sponsor", actor.spec.unit_id)
        action_id = self._emit("action.resolved", "dawn.sponsor", actor.spec.unit_id,
                               target_id, ["domain.status", "effect.buff", "trigger.action"],
                               amount={"outcome": "applied"})
        self.apply_basic_amplification(target_id, CHARACTER_TUNING["dawn"]["sponsor"], actor.spec.unit_id,
                                       mechanic_id="dawn.sponsor", caused_by=[action_id])
        self._change_energy(actor, CHARACTER_TUNING["dawn"]["sponsor_energy"], "dawn.sponsor")
        self._change_sp(1, "dawn.sponsor", actor.spec.unit_id)

    def _tidal_wave(self, actor: UnitState, target_id: str | None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.tidal_wave_fast(self, actor, target_id)
        if self.skill_points < 1:
            raise ValueError("Tidal Wave requires 1 Skill Point")
        tuning = CHARACTER_TUNING["angel"]
        mode = actor.tidal_wave_mode
        if mode == 0:
            targets, shape, multiplier = self._living_ids("enemy"), "aoe", tuning["tidal_aoe_quarters"]
        elif mode == 1:
            targets, shape, multiplier = self._blast_targets(target_id), "blast", tuning["tidal_blast_quarters"]
        else:
            targets, shape, multiplier = self._selected_targets(actor, "enemy", target_id), "single", tuning["tidal_single_quarters"]
        if not targets:
            raise ValueError("Tidal Wave requires a living enemy")
        self._change_sp(-1, "angel.tidal_wave", actor.spec.unit_id)
        self._attack(actor, targets, "magical", multiplier, mechanic_id="angel.tidal_wave",
                     distribution="full", target_shape=shape)
        actor.tidal_wave_mode = (mode + 1) % 3
        self._emit("status.changed", "angel.tidal_wave.mode", actor.spec.unit_id, actor.spec.unit_id,
                   ["domain.status"], state_change={"field": "tidal_wave_mode",
                                                   "before": mode + 1, "after": actor.tidal_wave_mode + 1})
        self._change_energy(actor, 20, "angel.tidal_wave")

    def _radiant_glow(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.radiant_glow_fast(self, actor)
        targets = self._living_ids("enemy")
        if not targets:
            raise ValueError("Radiant Glow requires a living enemy")
        tuning = CHARACTER_TUNING["aurora"]
        uid = actor.spec.unit_id
        if actor.cosmic_veil_stacks:
            before = actor.cosmic_veil_stacks
            actor.cosmic_veil_stacks -= 1
            self._emit("resource.changed", "aurora.cosmic_veil", uid, uid,
                       ["domain.resource", "action.skill"],
                       amount={"resource": "cosmic_veil_stacks", "spent": 1},
                       state_change={"field": "cosmic_veil_stacks", "before": before,
                                     "after": actor.cosmic_veil_stacks})
        elif self.skill_points >= 1:
            self._change_sp(-1, "aurora.radiant_glow", uid)
        else:
            raise ValueError("Radiant Glow requires a Skill Point or Cosmic Veil")
        action = self._emit("action.resolved", "aurora.radiant_glow", uid, None,
                            ["trigger.action", "action.skill", "effect.dot", "target.aoe"],
                            amount={"outcome": "applied"})
        for target_id in targets:
            target = self.units[target_id]
            previous = target.radiant_glow.get(uid)
            before = previous["stacks"] if previous else 0
            stacks = min(tuning["glow_max"], before + 1)
            instance = self._emit("status.refreshed" if previous else "status.applied",
                                  "aurora.radiant_glow", uid, target_id,
                                  ["domain.status", "effect.dot", "target.enemy"],
                                  amount={"stacks": stacks, "percent_per_stack": tuning["glow_percent"]},
                                  state_change={"field": "radiant_glow_stacks", "before": before, "after": stacks},
                                  duration={"value": tuning["glow_turns"], "unit": "target_turns",
                                            "tick_at": "turn_start", "remaining": tuning["glow_turns"]},
                                  caused_by=[action])
            target.radiant_glow[uid] = {"stacks": stacks, "remaining_turns": tuning["glow_turns"],
                                        "instance_id": instance}
        self._change_energy(actor, 20, "aurora.radiant_glow")

    def _tick_radiant_glow(self, target: UnitState) -> None:
        if self._fast_state and _tick_radiant_glow_fast and _tick_radiant_glow_fast(self, target):
            return
        tuning = CHARACTER_TUNING["aurora"]
        for source_id, glow in list(target.radiant_glow.items()):
            if not target.alive:
                break
            tick = self._emit("status.ticked", "aurora.radiant_glow", source_id, target.spec.unit_id,
                              ["domain.status", "effect.dot", "trigger.turn_start"],
                              amount={"stacks": glow["stacks"], "percent_per_stack": tuning["glow_percent"]},
                              caused_by=[glow["instance_id"]])
            amount = round_ratio(target.spec.stats.hp * tuning["glow_percent"] * glow["stacks"], 100)
            lost = self._fixed_hp_damage(target, amount, source_id, "aurora.radiant_glow", caused_by=[tick])
            source = self.units.get(source_id)
            if source is not None:
                self._siphon(source, lost, tick)
            if not target.alive:
                break
            glow["remaining_turns"] -= 1
            if glow["remaining_turns"] == 0:
                del target.radiant_glow[source_id]
                self._emit("status.expired", "aurora.radiant_glow", source_id, target.spec.unit_id,
                           ["domain.status", "effect.dot"], amount={"reason": "duration_elapsed"},
                           caused_by=[tick], effect_instance_id=glow["instance_id"])

    def _transfer_radiant_glow(self, target: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(target, _FastUnitState):
            return _cy_state.transfer_radiant_glow_fast(self, target)
        if not target.radiant_glow:
            return
        formation = self.formation[target.spec.side]
        index = formation.index(target.spec.unit_id)
        next_id = next((formation[(index + offset) % len(formation)]
                        for offset in range(1, len(formation))
                        if self.units[formation[(index + offset) % len(formation)]].alive), None)
        effects = list(target.radiant_glow.items())
        target.radiant_glow.clear()
        if next_id is None:
            return
        recipient = self.units[next_id]
        for source_id, glow in effects:
            transferred = round_ratio(glow["stacks"], 2)
            existing = recipient.radiant_glow.get(source_id)
            stacks = min(CHARACTER_TUNING["aurora"]["glow_max"],
                         transferred + (existing["stacks"] if existing else 0))
            remaining = max(glow["remaining_turns"], existing["remaining_turns"] if existing else 0)
            instance = self._emit("status.transferred", "aurora.radiant_glow", source_id, next_id,
                                  ["domain.status", "effect.dot", "trigger.reaction"],
                                  amount={"from": target.spec.unit_id, "transferred_stacks": transferred,
                                          "stacks": stacks, "remaining_turns": remaining},
                                  caused_by=[glow["instance_id"]])
            recipient.radiant_glow[source_id] = {"stacks": stacks, "remaining_turns": remaining,
                                                   "instance_id": instance}

    def _prismatic_field(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.prismatic_field_fast(self, actor)
        tuning = CHARACTER_TUNING["aurora"]
        uid = actor.spec.unit_id
        self._change_energy(actor, -actor.spec.ultimate_cost, "aurora.prismatic_field")
        before = actor.cosmic_veil_stacks
        actor.cosmic_veil_stacks = tuning["veil_stacks"]
        self._emit("resource.changed", "aurora.cosmic_veil", uid, uid, ["domain.resource"],
                   amount={"resource": "cosmic_veil_stacks"},
                   state_change={"field": "cosmic_veil_stacks", "before": before,
                                 "after": actor.cosmic_veil_stacks})
        actor.prismatic_field_turns = tuning["field_turns"]
        actor.prismatic_field_applied_turn = self.turn_counter if self.active_actor_id == uid else -1
        for ally_id in self.formation[actor.spec.side]:
            self.units[ally_id].field_attack_bonuses[uid] = tuning["field_attack"]
        action = self._emit("action.resolved", "aurora.prismatic_field", uid, None,
                            ["trigger.action", "action.ultimate"], amount={"outcome": "applied"})
        event = self._emit("status.applied", "aurora.prismatic_field", uid, uid,
                           ["domain.status", "action.ultimate", "effect.buff", "effect.attack_boost", "target.team"],
                           amount={"attack_percent": tuning["field_attack"]},
                           duration={"value": tuning["field_turns"], "unit": "source_turns",
                                     "tick_at": "turn_end", "remaining": tuning["field_turns"]},
                           caused_by=[action])
        self._aurora_advance(actor, event, "ultimate")

    def _aurora_advance(self, actor: UnitState, cause: str, reason: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.aurora_advance_fast(self, actor, cause, reason)
        if not actor.alive:
            return
        percent = CHARACTER_TUNING["aurora"]["advance"]
        before = actor.action_progress
        actor.action_progress += Fraction(percent, 100)
        uid = actor.spec.unit_id
        self._emit("turn.progress_changed", "aurora.prismatic_field", uid, uid,
                   ["domain.turn_order", "effect.action_advance", "target.self"],
                   amount={"action_advance_percent": percent, "reason": reason},
                   state_change={"field": "action_progress", "before": str(before),
                                 "after": str(actor.action_progress)}, caused_by=[cause])
        if before < 1 <= actor.action_progress:
            self._emit("turn.ready", "aurora.prismatic_field", uid, uid,
                       ["domain.turn_order", "trigger.action_advance"],
                       amount={"action_progress": str(actor.action_progress)}, caused_by=[cause])

    def _trigger_prismatic_field(self, attacker: UnitState, cause: str) -> None:
        if self._fast_state and _cy_state and isinstance(attacker, _FastUnitState):
            return _cy_state.trigger_prismatic_field_fast(self, attacker, cause)
        if not attacker.alive:
            return
        for uid in self.formation[attacker.spec.side]:
            source = self.units[uid]
            if uid != attacker.spec.unit_id and source.alive and source.prismatic_field_turns:
                self._aurora_advance(source, cause, "ally_attack")

    def _tick_prismatic_field(self, actor: UnitState) -> None:
        if self._fast_state and _tick_prismatic_field_fast and _tick_prismatic_field_fast(self, actor):
            return
        if not actor.prismatic_field_turns or actor.prismatic_field_applied_turn == self.turn_counter:
            return
        actor.prismatic_field_turns -= 1
        if actor.prismatic_field_turns:
            return
        uid = actor.spec.unit_id
        for ally_id in self.formation[actor.spec.side]:
            self.units[ally_id].field_attack_bonuses.pop(uid, None)
        self._emit("status.expired", "aurora.prismatic_field", uid, uid,
                   ["domain.status", "effect.buff", "effect.attack_boost"],
                   amount={"reason": "duration_elapsed"})

    def _monsoon_spring(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.monsoon_spring_fast(self, actor)
        targets = [uid for uid in self._living_ids("ally") if uid != actor.spec.unit_id]
        tuning = CHARACTER_TUNING["angel"]
        self._change_energy(actor, -actor.spec.ultimate_cost, "angel.monsoon_spring")
        before = actor.current_hp
        drained = min(max(0, before - 1), round_ratio(before * tuning["drain"], 100))
        actor.current_hp -= drained
        event = self._emit("health.drain", "angel.monsoon_spring", actor.spec.unit_id, actor.spec.unit_id,
                           ["domain.health", "effect.drain", "effect.toll"],
                           amount={"applied": drained, "unit": "HP"},
                           state_change={"field": "current_hp", "before": before, "after": actor.current_hp})
        for uid in targets:
            self.heal_flat(uid, drained, actor.spec.unit_id, "angel.monsoon_spring", caused_by=[event])
        previous = actor.empowered_hydration_turns
        actor.empowered_hydration_turns = tuning["hydration_turns"]
        self._emit("status.applied", "angel.hydration.empowered", actor.spec.unit_id, actor.spec.unit_id,
                   ["domain.status", "effect.buff", "effect.heal"],
                   amount={"percent": tuning["empowered_hydration"], "remaining": actor.empowered_hydration_turns},
                   state_change={"field": "empowered_hydration_turns", "before": previous,
                                 "after": actor.empowered_hydration_turns}, caused_by=[event])

    def _can_blood_shield(self, actor: UnitState) -> bool:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.can_blood_shield_fast(self, actor)
        return actor.alive and actor.current_hp > round_ratio(actor.spec.stats.hp, 5)

    def _blood_shield(self, actor: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.blood_shield_fast(self, actor)
        if self.skill_points < 1 or not self._can_blood_shield(actor):
            raise ValueError("Blood Shield requires 1 SP and enough HP to survive Drain")
        cost = round_ratio(actor.spec.stats.hp, 5)
        activation = self._emit("action.resolved", "logan.blood_shield", actor.spec.unit_id,
                                None, ["trigger.action", "target.allies", "effect.shield"],
                                amount={"outcome": "activated", "hp_cost": cost})
        self._change_sp(-1, "logan.blood_shield", actor.spec.unit_id)
        before = actor.current_hp
        actor.current_hp -= cost
        drain = self._emit("health.drain", "logan.blood_shield", actor.spec.unit_id,
                           actor.spec.unit_id, ["domain.health", "effect.toll", "effect.drain"],
                           amount={"percent": 20, "maximum_hp": actor.spec.stats.hp,
                                   "paid": cost, "unit": "HP"},
                           state_change={"field": "current_hp", "before": before,
                                         "after": actor.current_hp}, caused_by=[activation])
        if "logan.blood_shield.protection" not in actor.spec.disabled_mechanics:
            for uid in self._living_ids("ally"):
                self.grant_shield(uid, cost, actor.spec.unit_id, caused_by=[drain])

    def _ultimate(self, actor: UnitState, target_id: str | None) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.ultimate_fast(self, actor, target_id)
        if not actor.alive or actor.stunned_turns:
            raise ValueError("A downed or stunned unit cannot use an Ultimate")
        if actor.energy < actor.spec.ultimate_cost:
            raise ValueError("Not enough Ultimate energy")
        if actor.spec.character == "shade":
            self._change_energy(actor, -actor.spec.ultimate_cost, "shade.desolated_prison")
            actor.desolated_prison_turns = CHARACTER_TUNING["shade"]["desolated_prison_turns"]
            actor.desolated_prison_applied_turn = self.turn_counter if self.active_actor_id == actor.spec.unit_id else -1
            self._emit("status.applied", "shade.desolated_prison", actor.spec.unit_id, actor.spec.unit_id,
                       ["domain.status", "effect.buff", "action.ultimate"],
                       amount={"turns": actor.desolated_prison_turns},
                       duration={"value": actor.desolated_prison_turns, "unit": "target_turns",
                                 "tick_at": "turn_end", "remaining": actor.desolated_prison_turns})
        elif actor.spec.character == "soul" and actor.energy >= actor.spec.ultimate_cost:
            targets = self._living_ids("enemy")
            if not targets:
                raise ValueError("Lethal Slash requires at least one living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "soul.lethal_slash")
            action_id = self._attack(actor, targets, "true", CHARACTER_TUNING["soul"]["ultimate_quarters"],
                         mechanic_id="soul.lethal_slash", distribution="full",
                         trigger_follow_up=False, target_shape="aoe")
            before = actor.follow_up_charges
            actor.follow_up_charges = 5
            self._emit("resource.changed", "soul.lethal_slash", actor.spec.unit_id,
                       actor.spec.unit_id, ["domain.resource", "trigger.reaction"],
                       amount={"resource": "follow_up_charges", "set_to": 5},
                       state_change={"field": "follow_up_charges", "before": before, "after": 5},
                       caused_by=[action_id])
        elif actor.spec.character == "dawn":
            if (target_id is None or target_id == actor.spec.unit_id or target_id not in self.units
                    or self.units[target_id].spec.side != actor.spec.side or not self.units[target_id].alive):
                raise ValueError("Investment requires another living ally target")
            self._change_energy(actor, -actor.spec.ultimate_cost, "dawn.investment_ultimate")
            if "dawn.investment_ultimate" in actor.spec.disabled_mechanics:
                self._emit("action.resolved", "dawn.investment_ultimate",
                           actor.spec.unit_id, target_id, ["trigger.action"],
                           amount={"outcome": "benchmark_suppressed"})
                return
            advance = "dawn.investment_ultimate.advance" not in actor.spec.disabled_mechanics
            restore = "dawn.investment_ultimate.sp" not in actor.spec.disabled_mechanics
            energy = advance and "dawn.investment_ultimate.energy" not in actor.spec.disabled_mechanics
            target = self.units[target_id]
            action_id = self._emit("action.resolved", "dawn.investment_ultimate",
                                   actor.spec.unit_id, target_id,
                                   ["trigger.action", "effect.action_advance", "effect.buff"],
                                   amount={"outcome": "applied", "action_advance_percent": 100 if advance else 0,
                                           "skill_points_restored": CHARACTER_TUNING["dawn"]["investment_sp"] if restore else 0,
                                           "target_energy": CHARACTER_TUNING["dawn"]["investment_energy"] if energy else 0})
            if advance:
                before = target.action_progress
                target.action_progress += 1
                self._emit("turn.progress_changed", "dawn.investment_ultimate", actor.spec.unit_id,
                           target_id, ["domain.turn_order", "effect.action_advance", "target.ally"],
                           amount={"action_advance_percent": 100},
                           state_change={"field": "action_progress",
                                         "before": f"{before.numerator}/{before.denominator}",
                                         "after": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                           caused_by=[action_id])
                if before < 1 <= target.action_progress:
                    self._emit("turn.ready", "dawn.investment_ultimate", target_id,
                               target_id, ["domain.turn_order", "trigger.action_advance"],
                               amount={"action_progress": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                               caused_by=[action_id])
            if energy:
                self._change_energy(target, CHARACTER_TUNING["dawn"]["investment_energy"], "dawn.investment_ultimate.energy",
                                    actor.spec.unit_id, caused_by=[action_id])
            if restore:
                self._change_sp(CHARACTER_TUNING["dawn"]["investment_sp"], "dawn.investment_ultimate", actor.spec.unit_id)
        elif actor.spec.character == "dylan":
            targets = self._living_ids("enemy")
            if not targets:
                raise ValueError("Ambush requires at least one living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "dylan.ambush")
            action_id = self._attack(actor, targets, "physical", CHARACTER_TUNING["dylan"]["ultimate_quarters"],
                                     mechanic_id="dylan.ambush", distribution="full",
                                     target_shape="aoe")
            before = actor.action_progress
            actor.action_progress += 1
            self._emit("turn.progress_changed", "dylan.ambush", actor.spec.unit_id,
                       actor.spec.unit_id,
                       ["domain.turn_order", "effect.action_advance", "target.self"],
                       amount={"action_advance_percent": 100},
                       state_change={"field": "action_progress",
                                     "before": f"{before.numerator}/{before.denominator}",
                                     "after": f"{actor.action_progress.numerator}/{actor.action_progress.denominator}"},
                       caused_by=[action_id])
            if before < 1 <= actor.action_progress:
                self._emit("turn.ready", "dylan.ambush", actor.spec.unit_id,
                           actor.spec.unit_id,
                           ["domain.turn_order", "trigger.action_advance"],
                           amount={"action_progress": f"{actor.action_progress.numerator}/{actor.action_progress.denominator}"},
                           caused_by=[action_id])
        elif actor.spec.character == "aurora":
            self._prismatic_field(actor)
        elif actor.spec.character == "angel":
            self._monsoon_spring(actor)
        elif actor.spec.character == "lily":
            targets = self._living_ids("enemy")
            if not targets:
                raise ValueError("Primordial Energy requires a living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "lily.primordial_energy")
            action = self._attack(actor, targets, "magical", CHARACTER_TUNING["lily"]["ultimate_quarters"], mechanic_id="lily.primordial_energy",
                                  distribution="full", target_shape="aoe")
            self._lily_amplify(actor, action)
        elif actor.spec.character == "tsunade":
            targets = self._living_ids("enemy")
            if not targets:
                raise ValueError("Thrash requires at least one living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "tsunade.thrash")
            attack = self._attack(actor, targets, "physical", CHARACTER_TUNING["tsunade"]["ultimate_quarters"], mechanic_id="tsunade.thrash",
                                  distribution="full", target_shape="aoe")
            success, event = self._tsunade_roll(actor, "tsunade.thrash.attack_boost", CHARACTER_TUNING["tsunade"]["boost_chance"],
                                                 actor.spec.unit_id)
            if success and actor.alive:
                self._tsunade_boost(actor, event)
        elif actor.spec.character == "logan":
            targets = self._living_ids("enemy")
            if not targets:
                raise ValueError("Blood Thirst requires at least one living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "logan.blood_thirst")
            self._empower_blood_pact(actor)
            action = self._attack(actor, targets, "magical", CHARACTER_TUNING["logan"]["ultimate_quarters"],
                                  mechanic_id="logan.blood_thirst", distribution="full",
                                  target_shape="aoe")
            if actor.alive:
                if "logan.blood_thirst.taunt" not in actor.spec.disabled_mechanics:
                    for uid in self._living_ids("enemy"):
                        self.apply_taunt(uid, CHARACTER_TUNING["logan"]["taunt"], CHARACTER_TUNING["logan"]["taunt_turns"], actor.spec.unit_id, refresh=True,
                                         caused_by=[action])
        elif actor.spec.character == "luna":
            if not self._living_ids("enemy"):
                raise ValueError("Meteor Shower requires at least one living enemy")
            self._change_energy(actor, -actor.spec.ultimate_cost, "luna.meteor_shower")
            before = actor.meteor_shower_charges
            actor.meteor_shower_charges = 3
            activation_id = self._emit(
                "action.resolved", "luna.meteor_shower", actor.spec.unit_id,
                actor.spec.unit_id,
                ["domain.resource", "effect.buff", "trigger.action"],
                amount={"outcome": "activated", "charges_refilled": 3,
                        "immediate_launch_uses_charge": True},
                state_change={"field": "meteor_shower_charges", "before": before,
                              "after": actor.meteor_shower_charges})
            actor.meteor_shower_instance_id = activation_id
            self._launch_meteor_shower_attack(actor, caused_by=[activation_id])
        else:
            raise ValueError("This unit has no implemented Ultimate")

    def _launch_meteor_shower_attack(self, actor: UnitState,
                                     caused_by: list[str]) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.launch_meteor_shower_attack_fast(self, actor, caused_by)
        if actor.meteor_shower_charges <= 0 or not actor.alive:
            return
        targets = self._living_ids("enemy")
        if not targets:
            return
        before = actor.meteor_shower_charges
        actor.meteor_shower_charges -= 1
        charge_event = self._emit(
            "resource.changed", "luna.meteor_shower", actor.spec.unit_id,
            actor.spec.unit_id, ["domain.resource", "trigger.reaction"],
            amount={"resource": "meteor_shower_charges", "spent": 1},
            state_change={"field": "meteor_shower_charges", "before": before,
                          "after": actor.meteor_shower_charges},
            caused_by=caused_by)
        self._attack(actor, targets, "mixed", CHARACTER_TUNING["luna"]["meteor_quarters"],
                     mechanic_id="luna.meteor_shower", distribution="distributed",
                     target_shape="aoe", caused_by=[*caused_by, charge_event])
        if actor.meteor_shower_charges == 0:
            actor.meteor_shower_instance_id = None

    def _attack(self, actor: UnitState, target_ids: list[str], damage_type: str,
                multiplier_quarters: int, *, mechanic_id: str,
                distribution: str, target_shape: str | None = None,
                trigger_follow_up: bool = True,
                echo_percent: int | None = None,
                echo_source_id: str | None = None,
                damage_increase_percent: int = 0,
                amplification_sources: list[dict[str, Any]] | None = None,
                caused_by: list[str] | None = None) -> str:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.attack_fast(self, actor, target_ids, damage_type, multiplier_quarters, mechanic_id=mechanic_id, distribution=distribution, target_shape=target_shape, trigger_follow_up=trigger_follow_up, echo_percent=echo_percent, echo_source_id=echo_source_id, damage_increase_percent=damage_increase_percent, amplification_sources=amplification_sources, caused_by=caused_by)
        targets = [self.units[uid] for uid in target_ids if self.units[uid].alive]
        if not targets:
            raise ValueError("Attack requires at least one living target")
        sources = list(amplification_sources or [])
        next_magical = (list(actor.next_magical_amplification_sources)
                        if damage_type == "magical" else [])
        sources.extend(next_magical)
        if damage_type == "magical" and actor.magical_amplification_turns:
            sources.append({"source_id": actor.spec.unit_id, "percent": 25,
                            "instance_id": actor.magical_amplification_instance})
        if mechanic_id.endswith(".basic_attack"):
            sources.extend(actor.basic_amplification_sources)
        if damage_increase_percent < 0:
            raise ValueError("Damage increase cannot be negative")
        base = round_ratio(actor.damage_attack * multiplier_quarters, 4)
        increased = round_ratio(base * (100 + damage_increase_percent), 100)
        amplification = sum(source["percent"] for source in sources)
        total = round_ratio(increased * (100 + amplification), 100)
        if distribution == "distributed" and len(targets) > 1:
            base, remainder = divmod(total, len(targets))
            amounts = [base + (1 if i < remainder else 0) for i in range(len(targets))]
        else:
            amounts = [total] * len(targets)
        if target_shape is None:
            target_shape = "single" if len(targets) == 1 else "aoe"
        redirect = self._taunt_redirects.pop(actor.spec.unit_id, None)
        context_tags = [f"target.{target_shape}", f"distribution.{distribution}"]
        ricochet_trigger = (
            actor.spec.side == "ally" and
            any(target.marks.get("ricochet", 0) > 0 for target in targets)
        )
        action_id = self._emit("action.resolved", mechanic_id, actor.spec.unit_id, None,
                               ["trigger.action", f"damage.{damage_type}", *context_tags],
                               amount=(None if self.minimal_events else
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
                actor.spec.character == "dylan" and
                target.spec.side == "enemy" and
                target.marks.get("lethality", 0) > 0
            )
            hit = (_resolve_hit_fast(self, actor, target, amount, damage_type, action_id)
                   if self._fast_state and _resolve_hit_fast else NotImplemented)
            if hit is not NotImplemented:
                final_damage, critical, remaining_damage, applied, knockout = hit
            else:
                after_defense, defense_factor = self._apply_defense(
                    actor, target, amount, damage_type)
                vulnerability_percent = target.vulnerability_percent
                fortified = min(50, target.fortified_percent)
                adjusted = (_native_adjust_damage(after_defense, vulnerability_percent, fortified)
                            if self.minimal_events and _native_adjust_damage else NotImplemented)
                if adjusted is NotImplemented:
                    after_vulnerability = round_ratio(after_defense * (100 + vulnerability_percent), 100)
                    before_critical = round_ratio(after_vulnerability * (100 - fortified), 100)
                else:
                    after_vulnerability, before_critical = adjusted
                final_damage, critical = self._critical_damage(actor.spec.unit_id, before_critical)
                remaining_damage = self._absorb_shields(target, final_damage, action_id)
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
            damage_event_id = self._emit("health.damage", mechanic_id, actor.spec.unit_id, target.spec.unit_id,
                       ["domain.health", "effect.damage", f"damage.{damage_type}",
                        "metric.hp_loss", f"target.{target.spec.side}",
                        *(["effect.critical"] if critical else []), *context_tags],
                       amount=({"applied": applied, "shield_absorbed": final_damage - remaining_damage}
                               if self.minimal_events else
                              {"calculated": amount, "critical": critical,
                               "critical_multiplier": str(float(self._critical_multiplier(actor.spec.unit_id))) if critical else "1.0",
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
                               "attacker_attack": actor.effective_attack,
                               "damage_attack": actor.damage_attack,
                               "physical_defense": target.spec.stats.physical_defense,
                               "magical_defense": target.spec.stats.magical_defense,
                               "shield_absorbed": final_damage - remaining_damage,
                               "overkill": remaining_damage - applied, "applied": applied,
                               "damage_type": damage_type, "target_shape": target_shape,
                               "damage_distribution": distribution,
                               "multiplier_quarters": multiplier_quarters, "unit": "HP"}),
                       state_change=(None if self.minimal_events else
                                     {"field": "current_hp", "before": before,
                                      "after": target.current_hp}), caused_by=[action_id],
                       damage_type=damage_type, target_shape=target_shape,
                       damage_distribution=distribution,
                       multiplier_quarters=multiplier_quarters)
            source_damage_events.append(damage_event_id)
            if target.reflect_effects or final_damage > remaining_damage:
                reflect_hits.append((target, damage_event_id, applied, final_damage - remaining_damage))
            if knockout:
                self._emit(knockout, mechanic_id, actor.spec.unit_id, target.spec.unit_id,
                           ["domain.health", "effect.knockout"], caused_by=[action_id])
                self._remove_source_taunts(target)
            if actor.spec.character == "dylan" and target.spec.side == "enemy":
                self._resolve_lethality(actor, target, had_lethality_mark, action_id,
                                        critical=critical)
            affected.append(target.spec.unit_id)
            source_damage_applied.append((target.spec.unit_id, applied))
            if target.spec.side == "ally":
                self._change_energy(target, 5, "trigger.hit", actor.spec.unit_id)
        for defender, hit_id, hp_lost, shield_absorbed in reflect_hits:
            self._on_attack_received(actor, defender, hit_id, hp_lost, shield_absorbed)
        self._siphon(actor, sum(value for _, value in source_damage_applied), action_id)
        if actor.spec.character == "luna":
            for target_id in affected:
                target = self.units[target_id]
                if target.alive and target.spec.side == "enemy":
                    self._apply_ricochet_mark(actor, target, action_id)
        if next_magical:
            for source in next_magical:
                if source in actor.next_magical_amplification_sources:
                    actor.next_magical_amplification_sources.remove(source)
            self._emit("status.removed", "system.next_magical_amplification",
                       actor.spec.unit_id, actor.spec.unit_id,
                       ["domain.status", "effect.buff", "effect.amplification"],
                       amount={"reason": "next_magical_attack_used"},
                       caused_by=[s["instance_id"] for s in next_magical])
        if ricochet_trigger:
            self._resolve_ricochet(actor, source_damage_applied, damage_type, action_id,
                                   source_damage_events)
        if echo_percent is not None:
            self.apply_echo(echo_source_id or actor.spec.unit_id, source_damage_events, echo_percent)
        if trigger_follow_up and actor.spec.side == "ally" and actor.spec.character != "soul":
            self._trigger_soul_follow_up(affected, action_id)
        self._trigger_shade_desolated_prison(actor, action_id)
        if (actor.spec.character == "tsunade" and mechanic_id in {
                "tsunade.basic_attack", "tsunade.body_slam", "tsunade.thrash"}):
            if any(self.units[uid].spec.side != actor.spec.side for uid in affected):
                self._momentum(actor, 1, action_id, "attack_action")
        for uid in dict.fromkeys(affected):
            target = self.units[uid]
            if target.spec.character == "tsunade" and target.spec.side != actor.spec.side:
                self._momentum(target, 1, action_id, "attacked_by_entity", percent=10)
        self._trigger_prismatic_field(actor, action_id)
        return action_id

    def _remove_source_taunts(self, source: UnitState) -> None:
        if self._fast_state and _cy_state and isinstance(source, _FastUnitState):
            return _cy_state.remove_source_taunts_fast(self, source)
        if source.removed:
            self._transfer_radiant_glow(source)
        if source.prismatic_field_turns:
            source.prismatic_field_turns = 0
            for uid in self.formation[source.spec.side]:
                self.units[uid].field_attack_bonuses.pop(source.spec.unit_id, None)
            self._emit("status.expired", "aurora.prismatic_field", source.spec.unit_id,
                       source.spec.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
                       amount={"reason": "source_unavailable"})
        for unit in self.units.values():
            for taunt in list(unit.taunts):
                if taunt.source_id == source.spec.unit_id:
                    unit.taunts.remove(taunt)
                    self._emit("status.expired", "status.taunt", taunt.source_id,
                               unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                               amount={"reason": "source_unavailable"},
                               effect_instance_id=taunt.instance_id)

    def _apply_ricochet_mark(self, actor: UnitState, target: UnitState,
                             caused_by: str) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.apply_ricochet_mark_fast(self, actor, target, caused_by)
        if target.marks.get("ricochet", 0) > 0:
            return
        instance_id = f"evt_{self.sequence + 1:05d}"
        instance_id = self._emit(
            "status.applied", "luna.ricochet", actor.spec.unit_id,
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
        target.ricochet_owner_id = actor.spec.unit_id

    def _resolve_ricochet(self, actor: UnitState,
                          source_damage: list[tuple[str, int]],
                          damage_type: str, caused_by: str,
                          damage_events: list[str]) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.resolve_ricochet_fast(self, actor, source_damage, damage_type, caused_by, damage_events)
        owners = {self.units[uid].ricochet_owner_id for uid, _ in source_damage
                  if self.units[uid].marks.get("ricochet", 0) > 0}
        for owner_id in sorted(owner for owner in owners
                               if owner is not None and owner != actor.spec.unit_id):
            self._resolve_owned_ricochet(self.units[owner_id], source_damage,
                                        damage_type, caused_by, damage_events)

    def _resolve_owned_ricochet(self, actor: UnitState,
                               source_damage: list[tuple[str, int]],
                               damage_type: str, caused_by: str,
                               damage_events: list[str]) -> None:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.resolve_owned_ricochet_fast(self, actor, source_damage, damage_type, caused_by, damage_events)
        ricochet_amount = sum(
            round_ratio(applied, 10) for _, applied in source_damage)
        if ricochet_amount <= 0:
            return
        recipients = [self.units[uid] for uid in self._living_ids("enemy")
                      if self.units[uid].marks.get("ricochet", 0) > 0
                      and self.units[uid].ricochet_owner_id == actor.spec.unit_id]
        if not recipients:
            return
        reaction_id = self._emit(
            "action.resolved", "luna.ricochet", actor.spec.unit_id, None,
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
            final_amount = round_ratio(ricochet_amount * (100 + vulnerability_percent), 100)
            final_amount = round_ratio(final_amount * (100 - min(50, target.fortified_percent)), 100)
            remaining_damage = self._absorb_shields(target, final_amount, reaction_id)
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
            self._emit(
                "health.damage", "luna.ricochet", actor.spec.unit_id,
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
                self._emit(knockout, "luna.ricochet", actor.spec.unit_id,
                           target.spec.unit_id,
                           ["domain.health", "effect.knockout"],
                           caused_by=[reaction_id])
                self._remove_source_taunts(target)
        self._siphon(actor, total_hp_lost, reaction_id)

    def _resolve_lethality(self, actor: UnitState, target: UnitState,
                           was_marked: bool, caused_by: str, *, critical: bool = False) -> None:
        if (self._fast_state and _resolve_lethality_fast and
                _resolve_lethality_fast(self, actor, target, was_marked, caused_by, critical)):
            return
        if not target.alive:
            return
        if was_marked:
            threshold = CHARACTER_TUNING["dylan"][
                "critical_execute_threshold" if critical else "execute_threshold"]
            if target.current_hp * 100 <= target.spec.stats.hp * threshold:
                before = target.current_hp
                target.current_hp = 0
                target.removed = True
                self._emit("unit.removed", "dylan.lethality", actor.spec.unit_id,
                           target.spec.unit_id,
                           ["domain.health", "effect.mark", "effect.execute",
                            "effect.knockout", "metric.units_knocked_out"],
                           amount={"threshold_percent": threshold, "reason": "execute",
                                   "critical": critical},
                           state_change={"field": "current_hp", "before": before,
                                         "after": 0}, caused_by=[caused_by])
                self._remove_source_taunts(target)
            return

        instance_id = self._emit(
            "status.applied", "dylan.lethality", actor.spec.unit_id,
            target.spec.unit_id,
            ["domain.status", "effect.mark", "target.enemy"],
            amount={"mark": "lethality", "duration": 2, "unit": "target_turns"},
            state_change={"field": "marks.lethality", "before": 0, "after": 2},
            duration={"value": 2, "unit": "target_turns",
                      "tick_at": "turn_start", "remaining": 2})
        target.marks["lethality"] = 2
        target.mark_instance_ids["lethality"] = instance_id

    def _trigger_soul_follow_up(self, target_ids: list[str], caused_by: str) -> None:
        if self._fast_state and _cy_state:
            result = _cy_state.soul_follow_up_fast(self, target_ids, caused_by)
            if result is not NotImplemented:
                return result
        soul = next((u for u in self.units.values() if u.spec.character == "soul" and u.alive), None)
        if soul is None or soul.follow_up_charges <= 0:
            return
        targets = [uid for uid in target_ids if self.units[uid].alive]
        if not targets:
            return
        before = soul.follow_up_charges
        soul.follow_up_charges -= 1
        self._emit("resource.changed", "soul.follow_up", soul.spec.unit_id,
                   soul.spec.unit_id, ["domain.resource", "trigger.reaction"],
                   amount={"resource": "follow_up_charges", "spent": 1},
                   state_change={"field": "follow_up_charges", "before": before,
                                 "after": soul.follow_up_charges}, caused_by=[caused_by])
        self._attack(soul, targets, "true", CHARACTER_TUNING["soul"]["follow_up_quarters"], mechanic_id="soul.follow_up",
                     distribution="full" if len(targets) == 1 else "distributed",
                     target_shape="single" if len(targets) == 1 else "aoe",
                     trigger_follow_up=False, caused_by=[caused_by])

    def _change_energy(self, unit: UnitState, delta: int, mechanic_id: str,
                       actor_id: str | None = None, caused_by=None) -> None:
        if self._fast_state and _cy_state and isinstance(unit, _FastUnitState):
            return _cy_state.change_energy_fast(self, unit, delta, mechanic_id, actor_id, caused_by)
        before = unit.energy
        unit.energy = min(unit.spec.ultimate_cost, max(0, unit.energy + delta))
        if (self.minimal_events and unit.spec.side == "ally"
                and (before >= unit.spec.ultimate_cost) != (unit.energy >= unit.spec.ultimate_cost)):
            if unit.energy >= unit.spec.ultimate_cost:
                self._energy_ready_allies.add(unit.spec.unit_id)
            else:
                self._energy_ready_allies.discard(unit.spec.unit_id)
        if self.minimal_events and self.compact_events:
            self._omit_event()
            return
        self._emit("resource.changed", mechanic_id, actor_id or unit.spec.unit_id,
                   unit.spec.unit_id, ["domain.resource"],
                   amount={"resource": "ultimate_energy", "requested_delta": delta,
                           "applied_delta": unit.energy - before},
                   state_change={"field": "energy", "before": before, "after": unit.energy},
                   caused_by=caused_by)

    def _change_sp(self, delta: int, mechanic_id: str, actor_id: str | None) -> None:
        if self._fast_state and _cy_state:
            result = _cy_state.change_sp_fast(self, delta, mechanic_id, actor_id)
            if result is not NotImplemented:
                return result
        before = self.skill_points
        self.skill_points = min(self.max_skill_points, max(0, before + delta))
        if self.minimal_events and self.compact_events:
            self._omit_event()
            return
        self._emit("resource.changed", mechanic_id, actor_id, None,
                   ["domain.resource"],
                   amount={"resource": "skill_points", "requested_delta": delta,
                           "applied_delta": self.skill_points - before},
                   state_change={"field": "skill_points", "before": before,
                                 "after": self.skill_points})

    @staticmethod
    def _apply_defense(attacker: UnitState, target: UnitState, raw_damage: int,
                       damage_type: str) -> tuple[int, Fraction]:
        """Apply defense as a percentage of the attacker's base Attack.

        Mixed damage averages the two defenses before deriving its reduction.
        Negative defense therefore produces a damage factor above one. HP
        damage is rounded only after applying the full rational factor.
        """
        attack = attacker.damage_attack
        if damage_type == "true" or attack == 0:
            return raw_damage, Fraction(1)

        physical, magical = target.effective_defenses
        physical_pen, magical_pen = attacker.spec.penetration()
        if physical_pen or magical_pen:
            physical, magical = penetrated_defenses(
                target.spec.stats.physical_defense, target.spec.stats.magical_defense,
                physical, magical, physical_pen, magical_pen)
        factor = defense_factor_for(attack, physical, magical, damage_type,
                                    attacker.spec.defense_ignore_percent)
        return round_ratio(raw_damage * factor.numerator, factor.denominator), factor

    def _soul_basic_targets(self, primary: str | None) -> list[str]:
        if self._fast_state and _cy_state and isinstance(self.units.get(self.active_actor_id), _FastUnitState):
            return _cy_state.soul_basic_targets_fast(self, primary)
        enemies = self._living_ids("enemy")
        soul = self.units[self.active_actor_id]
        if soul.enhance_stacks >= 5:
            return enemies
        if soul.enhance_stacks >= 3:
            if primary not in enemies:
                raise ValueError("Enhanced Blast Basic Attack requires a primary enemy target")
            order = self.formation["enemy"]
            index = order.index(primary)
            return [uid for uid in order[max(0, index - 1):index + 2]
                    if uid in enemies]
        if primary not in enemies:
            raise ValueError("Basic Attack requires an enemy target")
        return [primary]

    def _blast_targets(self, primary: str | None) -> list[str]:
        enemies = self._living_ids("enemy")
        if primary not in enemies:
            raise ValueError("Blast attack requires a living primary enemy target")
        order = self.formation["enemy"]
        index = order.index(primary)
        return [uid for uid in order[max(0, index - 1):index + 2]
                if uid in enemies]

    def _selected_targets(self, actor: UnitState, side: str,
                          target_id: str | None) -> list[str]:
        if self._fast_state and _cy_state and isinstance(actor, _FastUnitState):
            return _cy_state.selected_targets_fast(self, actor, side, target_id)
        if target_id not in self._living_ids(side):
            raise ValueError(f"Select a living {side} target")
        return [target_id]

    def _living_ids(self, side: str) -> list[str]:
        if self._fast_state:
            result = _living_ids_fast(self.units, self.formation[side])
            if result is not NotImplemented:
                return result
        return [uid for uid in self.formation[side] if self.units[uid].alive]

    @staticmethod
    def _opposing_side(actor: UnitState) -> str:
        return "enemy" if actor.spec.side == "ally" else "ally"


class Battle(RuneCombatMixin, _BattleCore):
    """Combat resolver with Phase 1 Rune Set hooks."""

