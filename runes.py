"""Four-slot Rune equipment and set-strength calculation for Two-Tone."""

from __future__ import annotations

from dataclasses import dataclass

STAT_NAMES = ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance")
BASE_VALUES = dict(zip(STAT_NAMES, (80, 20, 5, 5, 20, 10)))


@dataclass(frozen=True)
class Rune:
    set_id: str
    # Main first, followed by three substats.
    stats: tuple[str, str, str, str]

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
                            else (BASE_VALUES[stat] * percent + 50) // 100)
        return result


