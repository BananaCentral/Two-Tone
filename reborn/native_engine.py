"""Rust battle adapter for explicit, versioned combat configurations."""
import ctypes as c
from functools import lru_cache
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CHARACTERS = ("soul", "dawn", "dylan", "luna", "logan", "lily", "tsunade", "angel", "aurora", "shade", "zero", "autumn", "hunter")
ENEMIES = ("monkey", "goblin", "slime", "tiger", "unicorn", "bear")
SETS = ("amplify", "recycle", "aftermath", "unity", "dark_matter", "eternal_sun",
        "thorns", "sharpness", "guiding_light", "adaptability")
STATS = ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance")
PROFILES = ("basic_focused", "skill_focused", "balanced")
GENERIC_ENEMIES = {"generic": 255, "generic_1_25": 254, "generic_1_5": 253, "generic_1_75": 252, "generic_2": 251, "generic_3": 250, "generic_2_5": 249, "generic_2_25": 248}
CHARACTER_IDS = {name: i for i, name in enumerate(CHARACTERS)} | {"generic": 255}
SET_IDS = {name: i for i, name in enumerate(SETS)} | {"neutral": 255}
STAT_IDS = {name: i for i, name in enumerate(STATS)}


@lru_cache(maxsize=1)
def library():
    filename = ("twotone_reborn.dll" if sys.platform == "win32" else
                "libtwotone_reborn.dylib" if sys.platform == "darwin" else "libtwotone_reborn.so")
    lib = c.CDLL(str(ROOT / "reborn/target/release" / filename))
    lib.reborn_abi_version.restype = c.c_uint32
    if lib.reborn_abi_version() != 16:
        raise RuntimeError("Rebuild the Reborn release library for ABI 16")
    byteptr = c.POINTER(c.c_uint8)
    lib.reborn_prepare.argtypes = [byteptr, c.c_size_t, byteptr, c.c_size_t, byteptr, c.c_uint8]
    lib.reborn_prepare.restype = c.c_void_p
    lib.reborn_run.argtypes = [c.c_void_p, c.POINTER(c.c_uint64), c.c_size_t, byteptr]
    lib.reborn_run.restype = c.c_int32
    lib.reborn_free.argtypes = [c.c_void_p]
    lib.reborn_free.restype = None
    lib.reborn_evaluate_groups.argtypes = [
        byteptr, c.c_size_t, byteptr, byteptr, byteptr, byteptr,
        c.POINTER(c.c_uint64), c.POINTER(c.c_size_t), c.c_size_t,
    ]
    lib.reborn_evaluate_groups.restype = c.c_int64
    return lib


def byte_array(values):
    return (c.c_uint8 * len(values))(*values)


@lru_cache(maxsize=32768)
def encoded_loadout(sets, layout):
    """Encode an immutable four-piece layout once across candidate jobs."""
    if not sets and not layout:
        return bytes([255] * 20)
    if len(sets) != 4 or len(layout) != 4:
        raise ValueError("Expected four Rune sets and stat pieces")
    data = bytearray()
    for set_id, stats in zip(sets, layout):
        if len(stats) != 4 or len(set(stats)) != 4:
            raise ValueError("A Rune requires four distinct stats")
        data.append(SET_IDS[set_id])
        data.extend(STAT_IDS[stat] for stat in stats)
    return bytes(data)


@lru_cache(maxsize=128)
def enemy_array(enemies):
    if not 1 <= len(enemies) <= 5:
        raise ValueError("Expected one to five enemies")
    return byte_array([GENERIC_ENEMIES[n] if n in GENERIC_ENEMIES else ENEMIES.index(n)
                       for n in enemies])


class BatchPlan:
    """Encoded encounter groups and seeds shared by all candidates in a stage."""
    def __init__(self, groups):
        if not 1 <= len(groups) <= 4096:
            raise ValueError("Expected one to 4096 encounter groups")
        foes, counts, profiles, seeds, sizes = [], [], [], [], []
        for enemies, profile, group_seeds in groups:
            encoded = enemy_array(tuple(enemies))
            foes.extend(encoded)
            foes.extend([255] * (5 - len(encoded)))
            counts.append(len(encoded))
            profiles.append(PROFILES.index(profile))
            group_seeds = tuple(group_seeds)
            if not group_seeds or any(s < 0 or s >= 2**64 for s in group_seeds):
                raise ValueError("Each group requires unsigned 64-bit seeds")
            seeds.extend(group_seeds)
            sizes.append(len(group_seeds))
        self.foes = byte_array(foes)
        self.counts = byte_array(counts)
        self.profiles = byte_array(profiles)
        self.seeds = (c.c_uint64 * len(seeds))(*seeds)
        self.sizes = (c.c_size_t * len(sizes))(*sizes)
        self.count = len(sizes)


class PreparedAllies:
    """Encode an allied loadout once for reuse across encounters and policies."""
    def __init__(self, team, runes):
        if not 1 <= len(team) <= 4:
            raise ValueError("Expected one to four allies")
        if len(runes) != len(team) or any(len(slots) not in (0, 4) for slots in runes):
            raise ValueError("Each ally must have zero or four runes")
        self.count = len(team)
        self.characters = byte_array([255 if n == "generic" else CHARACTERS.index(n) for n in team])
        self.equipment = byte_array([v for slots in runes for rune in
                          (slots or (None,) * 4)
                          for v in ((255,) * 5 if rune is None else
                                    (255 if rune.set_id == "neutral" else SETS.index(rune.set_id),
                                     *(STATS.index(s) for s in rune.stats)))])

    @classmethod
    def from_configuration(cls, config):
        """Encode coordinator configurations without constructing Rune objects."""
        if not 1 <= len(config) <= 4:
            raise ValueError("Expected one to four allies")
        allies = cls.__new__(cls)
        allies.count = len(config)
        allies.characters = byte_array([CHARACTER_IDS[name] for name, _, _ in config])
        equipment = b"".join(encoded_loadout(sets, layout) for _, sets, layout in config)
        allies.equipment = (c.c_uint8 * len(equipment)).from_buffer_copy(equipment)
        return allies

    def evaluate(self, plan):
        wins = library().reborn_evaluate_groups(
            self.characters, self.count, self.equipment, plan.foes, plan.counts,
            plan.profiles, plan.seeds, plan.sizes, plan.count)
        if wins < 0:
            raise RuntimeError("Rust battle group did not complete")
        return wins


class Prepared:
    def __init__(self, team, runes, enemies, profile):
        self._prepare(PreparedAllies(team, runes), enemies, profile)

    @classmethod
    def from_allies(cls, allies, enemies, profile):
        battle = cls.__new__(cls)
        battle._prepare(allies, enemies, profile)
        return battle

    def _prepare(self, allies, enemies, profile):
        foes = enemy_array(tuple(enemies))
        self.lib = library()
        self.handle = self.lib.reborn_prepare(allies.characters, allies.count, foes, len(enemies),
                                             allies.equipment, PROFILES.index(profile))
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
