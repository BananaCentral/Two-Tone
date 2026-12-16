"""Rune equipment and set-strength calculation for Two-Tone."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Iterable

from two_tone import Stats, UnitSpec, round_value

STAT_NAMES = ("hp", "attack", "physical_defense", "magical_defense", "speed")
BASE_VALUES = dict(zip(STAT_NAMES, (100, 20, 4, 4, 20)))
SET_STRENGTHS = {1: 25, 2: 50, 3: 100}


@dataclass(frozen=True)
class Rune:
    set_id: str
    main_stat: str
    sub_stats: tuple[str, str]

    def __post_init__(self) -> None:
        if not isinstance(self.set_id, str) or not self.set_id.strip():
            raise ValueError("A Rune requires a set ID")
        if len(self.sub_stats) != 2:
            raise ValueError("A Rune requires exactly two sub stats")
        selected = (self.main_stat, *self.sub_stats)
        if len(set(selected)) != 3 or any(stat not in BASE_VALUES for stat in selected):
            raise ValueError("Rune stats must be valid and distinct")

    def bonuses(self) -> dict[str, int]:
        result = dict.fromkeys(STAT_NAMES, 0)
        result[self.main_stat] = BASE_VALUES[self.main_stat] // 2
        for stat in self.sub_stats:
            result[stat] = BASE_VALUES[stat] // 4
        return result


@dataclass(frozen=True)
class EquippedRunes:
    unit: UnitSpec
    bonuses: dict[str, int]
    set_strengths: dict[str, int]


def equip_runes(unit: UnitSpec, runes: Iterable[Rune]) -> EquippedRunes:
    """Add Rune stats to a fresh spec and return the active set strengths.

    Set effects are reported for the caller to resolve once their individual
    abilities have been defined. The input spec is left unchanged.
    """
    runes = list(runes)
    if len(runes) > 3:
        raise ValueError("A character can equip at most three Runes")
    bonuses = dict.fromkeys(STAT_NAMES, 0)
    counts: dict[str, int] = {}
    for rune in runes:
        for stat, value in rune.bonuses().items():
            bonuses[stat] += value
        counts[rune.set_id] = counts.get(rune.set_id, 0) + 1
    stats = Stats(*(getattr(unit.stats, stat) + bonuses[stat] for stat in STAT_NAMES))
    return EquippedRunes(replace(unit, stats=stats), bonuses,
                         {key: SET_STRENGTHS[count] for key, count in counts.items()})


def scale_effect(value: int, strength_percent: int) -> int:
    """Scale a numeric set effect, rounding to a whole gameplay value."""
    if strength_percent not in (25, 50, 100):
        raise ValueError("Set strength must be 25, 50 or 100")
    return round_value(Fraction(value * strength_percent, 100))
