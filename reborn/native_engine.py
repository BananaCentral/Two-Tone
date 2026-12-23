"""Rust battle adapter for explicit, versioned combat configurations."""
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
    if lib.reborn_abi_version() != 4:
        raise RuntimeError("Rebuild the Reborn release library for ABI 4")
    byteptr = c.POINTER(c.c_uint8)
    lib.reborn_prepare.argtypes = [byteptr, c.c_size_t, byteptr, c.c_size_t, byteptr, c.c_uint8]
    lib.reborn_prepare.restype = c.c_void_p
    lib.reborn_add_stat_units.argtypes = [c.c_void_p, c.c_size_t, c.c_uint8, c.c_uint8]
    lib.reborn_add_stat_units.restype = c.c_int32
    lib.reborn_run.argtypes = [c.c_void_p, c.POINTER(c.c_uint64), c.c_size_t, byteptr]
    lib.reborn_run.restype = c.c_int32
    lib.reborn_free.argtypes = [c.c_void_p]
    lib.reborn_free.restype = None
    return lib


class Prepared:
    def __init__(self, team, runes, enemies, profile, *, probe=None):
        if not 1 <= len(team) <= 4 or not 1 <= len(enemies) <= 5:
            raise ValueError("Expected one to four allies and one to five enemies")
        if len(runes) != len(team) or any(len(slots) not in (0, 4) for slots in runes):
            raise ValueError("Each ally must have zero or four runes")
        self.lib = library()
        array = lambda values: (c.c_uint8 * len(values))(*values)
        chars = array([CHARACTERS.index(n) for n in team])
        foes = array([ENEMIES.index(n) for n in enemies])
        gear = array([v for slots in runes for rune in
                      (slots or (None,) * 4)
                      for v in ((255,) * 5 if rune is None else
                                (255 if rune.set_id == "neutral" else SETS.index(rune.set_id),
                                 *(STATS.index(s) for s in rune.stats)))])
        self.handle = self.lib.reborn_prepare(chars, len(team), foes, len(enemies), gear, PROFILES.index(profile))
        if not self.handle:
            raise ValueError("Rust rejected the battle configuration")
        if probe is not None:
            try:
                ally, stat, units = probe
                if (not 0 <= ally < len(team) or runes[ally] or stat not in STATS
                        or not 0 <= units <= 5):
                    raise ValueError("Invalid isolated stat probe")
                if self.lib.reborn_add_stat_units(self.handle, ally, STATS.index(stat), units):
                    raise ValueError("Rust rejected the stat probe")
            except Exception:
                self.close()
                raise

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
