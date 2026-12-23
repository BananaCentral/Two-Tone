"""Four-slot Rune equipment and set-strength calculation for Two-Tone."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Iterable

from combat_data import Stats, UnitSpec, round_value

STAT_NAMES = ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance")
BASE_VALUES = dict(zip(STAT_NAMES, (80, 20, 5, 5, 20, 10)))


@dataclass(frozen=True)
class Rune:
    set_id: str
    # Main first, followed by three substats.
    stats: tuple[str, str, str, str]

    @property
    def content_tags(self) -> frozenset[str]:
        from content_tags import RUNES, STAT_TAGS
        profile = RUNES.get(self.set_id.strip().lower().replace(" ", "_"))
        return (profile.tags | frozenset(STAT_TAGS[s] for s in self.stats)) if profile else frozenset()

    def __post_init__(self) -> None:
        if not isinstance(self.set_id, str) or not self.set_id.strip():
            raise ValueError("A Rune requires a set ID")
        if len(self.stats) != 4 or len(set(self.stats)) != 4:
            raise ValueError("A Rune requires one main and three distinct substats")
        if any(stat not in BASE_VALUES for stat in self.stats):
            raise ValueError("Unknown Rune stat")

    def bonuses(self) -> dict[str, int | float]:
        result = dict.fromkeys(STAT_NAMES, 0)
        for slot, stat in enumerate(self.stats):
            percent = 40 if slot == 0 else 20
            result[stat] = (BASE_VALUES[stat] * percent / 100 if stat == "critical_chance"
                            else round_value(Fraction(BASE_VALUES[stat] * percent, 100)))
        return result


STAT_TRIPLES = ((0, 1, 2, 3), (1, 2, 3, 4), (2, 3, 4, 5), (4, 5, 0, 1))


def balanced_runes(set_ids: Iterable[str], seed: int) -> list[Rune]:
    """Rotate stat allocations across all available stats."""
    ids = list(set_ids)
    if len(ids) > len(STAT_TRIPLES):
        raise ValueError("A character can equip at most four Runes")
    rotation = seed % len(STAT_NAMES)
    return [Rune(key, tuple(STAT_NAMES[(i + rotation) % len(STAT_NAMES)] for i in triple))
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
    if len({rune.stats[0] for rune in runes}) != len(runes):
        raise ValueError("Equipped Runes must have distinct main stats")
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
