"""Rust battle adapter for the existing synergy and shortlist coordinator."""
import ctypes as c
from functools import lru_cache
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CHARACTERS = ("soul", "dawn", "dylan", "luna", "logan", "lily", "tsunade", "angel", "aurora", "shade")
ENEMIES = ("monkey", "goblin", "slime", "tiger", "unicorn", "bear")
SETS = ("amplify", "recycle", "aftermath", "unity", "dark_matter", "eternal_sun",
        "thorns", "sharpness")
STATS = ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance")
PROFILES = ("basic_focused", "skill_focused", "balanced")


@lru_cache(maxsize=1)
def library():
    filename = ("twotone_reborn.dll" if sys.platform == "win32" else
                "libtwotone_reborn.dylib" if sys.platform == "darwin" else "libtwotone_reborn.so")
    lib = c.CDLL(str(ROOT / "reborn/target/release" / filename))
    lib.reborn_abi_version.restype = c.c_uint32
    if lib.reborn_abi_version() != 2:
        raise RuntimeError("Unsupported Reborn ABI")
    byteptr = c.POINTER(c.c_uint8)
    lib.reborn_prepare.argtypes = [byteptr, c.c_size_t, byteptr, c.c_size_t, byteptr, c.c_uint8]
    lib.reborn_prepare.restype = c.c_void_p
    lib.reborn_run.argtypes = [c.c_void_p, c.POINTER(c.c_uint64), c.c_size_t, byteptr]
    lib.reborn_run.restype = c.c_int32
    lib.reborn_free.argtypes = [c.c_void_p]
    lib.reborn_free.restype = None
    return lib


class Prepared:
    def __init__(self, team, runes, enemies, profile):
        if not 1 <= len(team) <= 4 or not 1 <= len(enemies) <= 5:
            raise ValueError("Expected one to four allies and one to five enemies")
        if len(runes) != len(team) or any(len(slots) != 4 for slots in runes):
            raise ValueError("Each ally must have exactly four runes")
        self.lib = library()
        array = lambda values: (c.c_uint8 * len(values))(*values)
        chars = array([CHARACTERS.index(n) for n in team])
        foes = array([ENEMIES.index(n) for n in enemies])
        gear = array([v for slots in runes for rune in slots
                      for v in (SETS.index(rune.set_id), *(STATS.index(s) for s in rune.stats))])
        self.handle = self.lib.reborn_prepare(chars, len(team), foes, len(enemies), gear, PROFILES.index(profile))
        if not self.handle:
            raise ValueError("Rust rejected the battle configuration")

    def close(self):
        if getattr(self, "handle", None):
            self.lib.reborn_free(self.handle)
            self.handle = None

    def __del__(self):
        self.close()

    def run(self, seeds):
        seeds = tuple(seeds)
        if not seeds:
            return []
        if any(s < 0 or s >= 2**64 for s in seeds):
            raise ValueError("Seeds must fit unsigned 64-bit integers")
        values = (c.c_uint64 * len(seeds))(*seeds)
        results = (c.c_uint8 * len(seeds))()
        if self.lib.reborn_run(self.handle, values, len(seeds), results) or 2 in results:
            raise RuntimeError("Rust battle did not complete")
        return [bool(v) for v in results]


@lru_cache(maxsize=8192)
def baseline_runes(name, sets, team):
    from rune_synergy import synergy_runes
    return tuple(synergy_runes(name, sets, 0, team=team))


@lru_cache(maxsize=8192)
def equipment(team, loadout_key, override):
    from runes import Rune
    loadouts = dict(loadout_key)
    gear = []
    for name in team:
        if override and name == override[0]:
            gear.append(tuple(Rune(s, triple) for s, triple in zip(loadouts[name], override[1])))
        else:
            gear.append(baseline_runes(name, loadouts[name], team))
    return tuple(gear)


def prepared(team, loadout_key, override, label, profile):
    """Prepare a fresh Rust battle for each batch."""
    from rating_report import PHASE1_LINEUPS
    return Prepared(team, equipment(team, loadout_key, override), PHASE1_LINEUPS[label], profile)


def battle_values(team, loadouts, override, label, profile, seeds):
    key = tuple((n, tuple(loadouts[n])) for n in team)
    # Both selected layouts and synergy_runes are seed-independent.
    battle = prepared(tuple(team), key, override, label, profile)
    try:
        return battle.run(seeds)
    finally:
        battle.close()
