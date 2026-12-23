"""Helpers for constructing legal equipment in combat tests."""
from runes import Rune, equip_runes


def equip_test_runes(unit, runes):
    """Keep each piece's stats while assigning distinct main stats."""
    pieces = []
    mains = set()
    for rune in runes:
        stats = list(rune.stats)
        index = next((i for i, stat in enumerate(stats) if stat not in mains), None)
        if index is None:
            raise ValueError("Test layout cannot assign distinct main stats")
        stats[0], stats[index] = stats[index], stats[0]
        mains.add(stats[0])
        pieces.append(Rune(rune.set_id, tuple(stats)))
    return equip_runes(unit, pieces)


def fixture_layout(stats):
    """Four legal pieces using the same four stats with different mains."""
    stats = tuple(stats)
    if len(stats) != 4 or len(set(stats)) != 4:
        raise ValueError("Fixture layout requires four distinct stats")
    return tuple((stats[i], *stats[:i], *stats[i + 1:]) for i in range(4))
