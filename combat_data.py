"""Immutable combat specifications used by the Reborn coordinator."""
from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property, lru_cache
from typing import Iterable
from balance_parameters import CHARACTER_STATS, CHARACTER_TUNING

def round_ratio(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("Denominator must be positive")
    if numerator < 0:
        return -((-2 * numerator + denominator) // (2 * denominator))
    return (2 * numerator + denominator) // (2 * denominator)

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


def monkey_spec(unit_id: str = "monkey") -> UnitSpec:
    return UnitSpec(unit_id, "Monkey", "enemy", Stats(64, 16, 3, 3, 32, 16),
                    character="monkey", basic_damage_type="mixed",
                    basic_multiplier_quarters=4)


def goblin_spec(unit_id: str = "goblin") -> UnitSpec:
    return UnitSpec(unit_id, "Goblin", "enemy", Stats(80, 28, 5, 3, 20, 10),
                    character="goblin", basic_damage_type="physical",
                    basic_multiplier_quarters=4)


def slime_spec(unit_id: str = "slime") -> UnitSpec:
    return UnitSpec(unit_id, "Slime", "enemy", Stats(144, 16, 4, 11, 8, 0),
                    character="slime", basic_damage_type="magical",
                    basic_multiplier_quarters=4)


def tiger_spec(unit_id: str = "tiger") -> UnitSpec:
    return UnitSpec(unit_id, "Tiger", "enemy", Stats(128, 48, 4, 4, 48, 36),
                    character="tiger", basic_damage_type="physical",
                    basic_multiplier_quarters=3, starting_speed_boost_percent=50)


def unicorn_spec(unit_id: str = "unicorn") -> UnitSpec:
    return UnitSpec(unit_id, "Unicorn", "enemy", Stats(192, 32, 10, 14, 64, 0),
                    character="unicorn", basic_damage_type="magical",
                    basic_multiplier_quarters=3, starting_fortified_percent=25)


def bear_spec(unit_id: str = "bear") -> UnitSpec:
    return UnitSpec(unit_id, "Bear", "enemy", Stats(384, 60, 6, 6, 60, 48),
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


def zero_spec(unit_id: str = "zero") -> UnitSpec:
    return UnitSpec(unit_id, "Zero", "ally", Stats(*CHARACTER_STATS["zero"]),
                    character="zero", ultimate_cost=CHARACTER_TUNING["zero"]["ultimate_cost"],
                    basic_damage_type="magical",
                    basic_multiplier_quarters=CHARACTER_TUNING["zero"]["basic_quarters"])
