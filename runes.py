"""Four-slot Rune equipment and set-strength calculation for Two-Tone."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Iterable

from two_tone import Stats, UnitSpec, round_value

STAT_NAMES = ("hp", "attack", "physical_defense", "magical_defense", "speed")
BASE_VALUES = dict(zip(STAT_NAMES, (100, 20, 4, 4, 20)))


@dataclass(frozen=True)
class Rune:
    set_id: str
    main_stat: str
    sub_stats: tuple[str, str]

    @property
    def content_tags(self) -> frozenset[str]:
        from content_tags import RUNES
        profile = RUNES.get(self.set_id.strip().lower().replace(" ", "_"))
        return profile.tags if profile else frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.set_id, str) or not self.set_id.strip():
            raise ValueError("A Rune requires a set ID")
        stats = (self.main_stat, *self.sub_stats)
        if len(self.sub_stats) != 2 or len(set(stats)) != 3:
            raise ValueError("A Rune requires one main stat and two distinct substats")
        if any(stat not in BASE_VALUES for stat in stats):
            raise ValueError("Unknown Rune stat")

    def bonuses(self) -> dict[str, int]:
        result = dict.fromkeys(STAT_NAMES, 0)
        result[self.main_stat] = BASE_VALUES[self.main_stat] // 2
        for stat in self.sub_stats:
            result[stat] = BASE_VALUES[stat] // 4
        return result


STAT_TRIPLES = ((0, 1, 2), (1, 2, 3), (2, 3, 4), (4, 0, 1))


def balanced_runes(set_ids: Iterable[str], seed: int) -> list[Rune]:
    """Rotate main and substats evenly over each five-seed block."""
    ids = list(set_ids)
    if len(ids) > len(STAT_TRIPLES):
        raise ValueError("A character can equip at most four Runes")
    rotation = seed % len(STAT_NAMES)
    return [Rune(key, STAT_NAMES[(triple[0] + rotation) % 5],
                 tuple(STAT_NAMES[(i + rotation) % 5] for i in triple[1:]))
            for key, triple in zip(ids, STAT_TRIPLES)]


@dataclass(frozen=True)
class EquippedRunes:
    unit: UnitSpec
    bonuses: dict[str, int]
    set_strengths: dict[str, int]


def equip_runes(unit: UnitSpec, runes: Iterable[Rune]) -> EquippedRunes:
    """Add Rune stats to a fresh spec and report active set strengths.

    Active set strengths are attached to the equipped unit for combat resolution.
    """
    runes = list(runes)
    if len(runes) > 4:
        raise ValueError("A character can equip at most four Runes")
    bonuses = dict.fromkeys(STAT_NAMES, 0)
    counts: dict[str, int] = {}
    for rune in runes:
        for stat, value in rune.bonuses().items():
            bonuses[stat] += value
        counts[rune.set_id] = counts.get(rune.set_id, 0) + 1
    strengths = {key: (100 if count == 4 else 50)
                 for key, count in counts.items() if count >= 2}
    stats = Stats(*(getattr(unit.stats, stat) + bonuses[stat] for stat in STAT_NAMES))
    normalized = {key.strip().lower().replace(" ", "_"): value for key, value in strengths.items()}
    return EquippedRunes(replace(unit, stats=stats, rune_set_strengths=tuple(sorted(normalized.items()))),
                         bonuses, strengths)


def scale_effect(value: int, strength_percent: int) -> int:
    """Scale a numeric set effect, rounding to a whole gameplay value."""
    if strength_percent not in (50, 100):
        raise ValueError("Set strength must be 50 or 100")
    return round_value(Fraction(value * strength_percent, 100))
