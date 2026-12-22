"""Equip deterministic, legal Rune layouts for Python/Rust parity fixtures."""
from runes import Rune, equip_runes


def equip_fixture_runes(unit, runes):
    pieces = []
    for index, rune in enumerate(runes):
        stats = list(rune.stats)
        main_index = index % len(stats)
        stats[0], stats[main_index] = stats[main_index], stats[0]
        pieces.append(Rune(rune.set_id, tuple(stats)))
    return equip_runes(unit, pieces)
