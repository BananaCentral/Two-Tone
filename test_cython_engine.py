"""Compare the optional compiled engine with the Python reference."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from cython_bootstrap import build_directory

ROOT = Path(__file__).resolve().parent
PROBE = r"""
import hashlib, json, random, sys
if sys.argv[1] != "-":
    sys.path.insert(0, sys.argv[1])
import two_tone as t
from rating_runner import run_weighted_battle
from runes import balanced_runes, equip_runes
if sys.argv[1] != "-":
    assert t._FastUnitState is not None
names = ("soul dawn dylan luna logan tsunade lily angel aurora shade").split()
factories = [getattr(t, name + "_spec") for name in names]
rng = random.Random(918)
digest = hashlib.sha256()
for seed in range(100):
    team = [factory() for factory in rng.sample(factories, 4)]
    sets = "amplify recycle aftermath dark_matter eternal_sun thorns sharpness armored_assault".split()
    team = [equip_runes(unit, balanced_runes(rng.choices(sets, k=4), seed)).unit
            for unit in team]
    enemies = rng.choice([["tiger", "unicorn", "monkey", "slime"],
                          ["bear", "tiger", "goblin", "slime"], ["monkey"] * 5])
    profile = rng.choice(["balanced", "basic_focused", "skill_focused"])
    result = run_weighted_battle(team, enemies, profile, seed=seed,
                                 outcome_only=seed > 2, include_state=True,
                                 include_events=seed <= 2)
    digest.update(json.dumps(result, sort_keys=True, default=str).encode())
print(digest.hexdigest())
"""


class CythonParityTests(unittest.TestCase):
    def test_native_scalar_statuses_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
from fractions import Fraction
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies

def make(native):
    saved = t._FastUnitState
    try:
        if not native:
            t._FastUnitState = None
        return Phase1Battle([t.lily_spec()], phase1_enemies(["monkey"]),
                            seed=12, compact_events=True, minimal_events=True)
    finally:
        t._FastUnitState = saved

for turns in (1, 2, 4):
    battles = [make(False), make(True)]
    for b in battles:
        u = b.units["lily"]
        u.action_progress = Fraction(1)
        u.stunned_turns = turns
        u.magical_amplification_turns = turns
        u.magical_amplification_applied_turn = -1
        u.magical_amplification_instance = "amp"
        u.prismatic_field_turns = turns
        u.prismatic_field_applied_turn = -1
        u.field_attack_bonuses["lily"] = 25
    for _ in range(5):
        for b in battles:
            u = b.units["lily"]
            b._tick_lily_amplification(u)
            b._tick_prismatic_field(u)
            if u.stunned_turns:
                u.action_progress = Fraction(1)
                assert not b.start_turn("lily")
        a, c = (b.units["lily"] for b in battles)
        for field in ("stunned_turns", "magical_amplification_turns",
                      "magical_amplification_instance", "prismatic_field_turns"):
            assert getattr(a, field) == getattr(c, field), (turns, field)
        assert dict(a.field_attack_bonuses.items()) == dict(c.field_attack_bonuses.items())
        assert battles[0].sequence == battles[1].sequence
    assert battles[0].events == battles[1].events

u = make(True).units["lily"]
for value in (Fraction(3, 2), 2**100, None, 0, 5):
    u.stunned_turns = value
    assert u.stunned_turns == value
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_timeline_matches_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
from fractions import Fraction
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies

def make(native, seed):
    saved = t._FastUnitState
    try:
        if not native:
            t._FastUnitState = None
        return Phase1Battle([t.soul_spec(), t.luna_spec(), t.angel_spec()],
                            phase1_enemies(["monkey", "tiger", "slime"]),
                            seed=seed, compact_events=True, minimal_events=True)
    finally:
        t._FastUnitState = saved

rng = random.Random(911)
for seed in range(150):
    battles = [make(native, seed) for native in (False, True)]
    progress = [Fraction(rng.randrange(-10, 10), rng.choice([7, 11, 13, 17]))
                for _ in battles[0].units]
    elapsed = Fraction(rng.randrange(100), 13)
    for battle in battles:
        battle.elapsed_cycles = elapsed
        for unit, value in zip(battle.units.values(), progress):
            unit.action_progress = value
    for _ in range(4):
        ready = [battle.ready_turns() for battle in battles]
        assert ready[0] == ready[1], (seed, ready)
        assert battles[0].elapsed_cycles == battles[1].elapsed_cycles, seed
        assert battles[0].sequence == battles[1].sequence, seed
        assert [u.action_progress for u in battles[0].units.values()] == [
            u.action_progress for u in battles[1].units.values()], seed
        for battle, ids in zip(battles, ready):
            for uid in ids:
                battle.units[uid].action_progress -= 1
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_status_ticks_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
import _twotone_cy_state as cy
from enemy_controller import Phase1Battle, phase1_enemies

def make(native, seed):
    saved = t._FastUnitState
    try:
        if not native:
            t._FastUnitState = None
        return Phase1Battle([t.luna_spec()], phase1_enemies(["monkey"]),
                            seed=seed, compact_events=True, minimal_events=True)
    finally:
        t._FastUnitState = saved

rng = random.Random(781)
for seed in range(100):
    battles = [make(native, seed) for native in (False, True)]
    marks = [(key, rng.randrange(1, 5)) for key in ("ricochet", "lethality", "test")]
    exposed = [(rng.randrange(1, 5), f"mark{i}", f"vuln{i}") for i in range(rng.randrange(4))]
    shreds = [(rng.choice(["both", "physical", "magical"]), rng.randrange(1, 50),
               rng.randrange(1, 5), f"shred{i}", "luna") for i in range(rng.randrange(4))]
    vulnerabilities = [(rng.randrange(1, 50), rng.randrange(1, 5), f"v{i}", "luna")
                       for i in range(rng.randrange(4))]
    reflects = [("luna", rng.randrange(1, 50), rng.randrange(1, 5), f"r{i}",
                 rng.choice([-1, 0, 1])) for i in range(rng.randrange(4))]
    taunts = [("luna", 25, rng.randrange(1, 5), f"taunt{i}") for i in range(rng.randrange(4))]
    critical = [(rng.randrange(1, 5), f"crit{i}", rng.choice([-1, 0, 1]))
                for i in range(rng.randrange(4))]
    for native, battle in enumerate(battles):
        unit = battle.units["monkey_1"]
        for key, turns in marks:
            unit.marks[key] = turns
            unit.mark_instance_ids[key] = "id_" + key
        unit.ricochet_owner_id = "luna"
        for field, name, args_list in (
            ("exposed_stacks", "ExposedStackState", exposed),
            ("shred_effects", "ShredState", shreds),
            ("vulnerability_effects", "VulnerabilityState", vulnerabilities),
            ("reflect_effects", "ReflectState", reflects),
            ("taunts", "TauntState", taunts),
            ("timed_critical_boosts", "TimedCriticalBoostState", critical)):
            for args in args_list:
                effect = cy._new_effect(name, *args) if native else getattr(t, name)(*args)
                getattr(unit, field).append(effect)
    for _ in range(5):
        for battle in battles:
            battle._tick_marks(battle.units["monkey_1"])
            battle._tick_reflect(battle.units["monkey_1"])
            battle._tick_taunts(battle.units["monkey_1"])
            battle._tick_critical_boosts(battle.units["monkey_1"])
        a, b = (battle.units["monkey_1"] for battle in battles)
        assert dict(a.marks.items()) == dict(b.marks.items()), seed
        assert a.ricochet_owner_id == b.ricochet_owner_id, seed
        for field in ("exposed_stacks", "shred_effects", "vulnerability_effects", "reflect_effects",
                      "taunts", "timed_critical_boosts"):
            assert [x.remaining_turns for x in getattr(a, field)] == [
                x.remaining_turns for x in getattr(b, field)], seed
        assert battles[0].sequence == battles[1].sequence, seed
    assert battles[0].events == battles[1].events, seed
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_shields_and_reflect_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies

def make(native, seed):
    saved = t._FastUnitState
    try:
        if not native:
            t._FastUnitState = None
        return Phase1Battle([t.soul_spec()], phase1_enemies(["monkey"]),
                            seed=seed, compact_events=True, minimal_events=True)
    finally:
        t._FastUnitState = saved

rng = random.Random(76)
for seed in range(80):
    shields = [rng.randrange(1, 30) for _ in range(rng.randrange(1, 5))]
    reflects = [rng.randrange(1, 101) for _ in range(rng.randrange(1, 4))]
    multiplier = rng.randrange(1, 12)
    battles = [make(native, seed) for native in (False, True)]
    for b in battles:
        for amount in shields:
            b.grant_shield("soul", amount, "soul")
        for percent in reflects:
            b.apply_reflect("soul", percent, 2, "soul")
        b._attack(b.units["monkey_1"], ["soul"], "true", multiplier,
                  mechanic_id="test.attack", distribution="full")
    reference, native = battles
    assert native.events == reference.events, seed
    for uid in ("soul", "monkey_1"):
        a, b = native.units[uid], reference.units[uid]
        assert a.current_hp == b.current_hp, seed
        assert [s.amount for s in a.shields] == [s.amount for s in b.shields], seed
    assert native.sequence == reference.sequence, seed
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_stat_modifiers_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies
from _twotone_cy_state import NativeShredState, NativeVulnerabilityState, NativeTimedAttackBoostState
b = Phase1Battle([t.soul_spec()], phase1_enemies(["monkey"]), seed=1,
                 compact_events=True, minimal_events=True)
u = b.units["soul"]
rng = random.Random(981)
for _ in range(300):
    u.attack_boost_percent = rng.randrange(-200, 300)
    u.timed_attack_boosts.clear()
    u.shred_effects.clear()
    u.vulnerability_effects.clear()
    for i in range(rng.randrange(5)):
        u.timed_attack_boosts.append(NativeTimedAttackBoostState(rng.randrange(-50, 100), 2, str(i), "soul", 0))
        u.shred_effects.append(NativeShredState(rng.choice(["both", "physical", "magical"]),
                                                rng.randrange(-50, 100), 2, str(i), "soul"))
        u.vulnerability_effects.append(NativeVulnerabilityState(rng.randrange(-50, 100), 2, str(i), "soul"))
    boost = u.attack_boost_percent + sum(x.percent for x in u.timed_attack_boosts) + sum(u.field_attack_bonuses.values())
    assert u.effective_attack == t.round_ratio(u.base_attack * (100 + boost), 100)
    physical = sum(x.percent for x in u.shred_effects if x.kind in ("both", "physical"))
    magical = sum(x.percent for x in u.shred_effects if x.kind in ("both", "magical"))
    assert u.effective_defenses == (t.shredded_defense(u.physical_defense, physical),
                                    t.shredded_defense(u.magical_defense, magical))
    assert u.vulnerability_percent == sum(x.percent for x in u.vulnerability_effects)
u.attack_boost_percent = 0.5
boost = 0.5 + sum(x.percent for x in u.timed_attack_boosts)
assert u.effective_attack == t.round_ratio(u.base_attack * (100 + boost), 100)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_collection_buffers_match_order_and_release_references(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import gc, random, sys, weakref
sys.path.insert(0, sys.argv[1])
from _twotone_cy_state import NativeEffectVector, NativeEffectMap
rng = random.Random(1729)
native, reference = NativeEffectVector(), []
mapping, expected = NativeEffectMap(), {}
for i in range(3000):
    if reference and rng.randrange(3) == 0:
        index = rng.randrange(-len(reference), len(reference))
        assert native.pop(index) == reference.pop(index)
    else:
        native.append(i)
        reference.append(i)
    key = str(rng.randrange(20))
    if key in expected and rng.randrange(3) == 0:
        assert mapping.pop(key) == expected.pop(key)
    else:
        mapping[key] = expected[key] = i
    assert list(native) == reference
    assert native[::-2] == reference[::-2]
    assert mapping.items() == list(expected.items())
    assert dict(mapping) == expected
class Item:
    pass
item = Item()
ref = weakref.ref(item)
native.append(item)
mapping["item"] = item
del item
native.clear()
assert ref() is not None
mapping.clear()
gc.collect()
assert ref() is None
class Collision:
    def __init__(self, value):
        self.value = value
    def __hash__(self):
        return 7
    def __eq__(self, other):
        return isinstance(other, Collision) and self.value == other.value
keys = [Collision(i) for i in range(80)]
mapping, expected = NativeEffectMap(), {}
for key in keys:
    mapping[key] = expected[key] = key.value
for key in keys[::2]:
    assert mapping.pop(key) == expected.pop(key)
for key in keys:
    assert mapping.get(Collision(key.value)) == expected.get(Collision(key.value))
assert mapping.items() == list(expected.items())
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_effect_fields_preserve_snapshots_and_mutations(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies
b = Phase1Battle([t.logan_spec(), t.aurora_spec()], phase1_enemies(["monkey"]),
                 seed=9, compact_events=True, minimal_events=True)
target = b.units["monkey_1"]
b.apply_slow("monkey_1", 25, 2, "aurora", "test.slow")
b.apply_bleed("monkey_1", "logan")
b._empower_blood_pact(b.units["logan"])
b._radiant_glow(b.units["aurora"])
assert target.slows[0].copy() == {
    "source_id": "aurora", "mechanic_id": "test.slow",
    "percent": 25, "remaining_turns": 2}
assert target.bleed_stacks[0].copy()["source_id"] == "logan"
assert target.radiant_glow["aurora"].copy()["stacks"] == 1
assert b.units["aurora"].blood_pact_boosts["logan"].copy()["remaining_turns"] > 0
assert not isinstance(target.slows[0], dict)
target.slows[0]["remaining_turns"] = 1.5
b._end_slow(target)
assert target.slows[0]["remaining_turns"] == 0.5
assert b.state()["units"]
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_compact_event_log_materializes_as_mutable_list(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import TEST_PROFILES
from _twotone_cy_state import NativeEventLog, run_compact_battle_loop
b = Phase1Battle([t.dylan_spec()], phase1_enemies(["monkey"]), seed=5,
                 compact_events=True, minimal_events=True)
from _twotone_cy_state import NativeRandom
b.action_rng, b.target_rng, b.tie_rng = (NativeRandom(i) for i in (1, 2, 3))
run_compact_battle_loop(b, TEST_PROFILES["balanced"], 100, "highest_attack")
log = b._event_log
assert isinstance(log, NativeEventLog)
assert len(log) > 0
entries = log[:]
assert any(e["event_type"] == "health.damage" for e in entries)
events = b.events
assert type(events) is list and events == entries
assert b.events is events
index = next(i for i, e in enumerate(events) if e["event_type"] == "health.damage")
events[index]["amount"]["test"] = 1
assert b._event_log[index]["amount"]["test"] == 1
assert log[index]["amount"]["test"] == 1
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_random_matches_python_stream(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
from _twotone_cy_state import NativeRandom
for seed in (0, 1, -1, 2**64 + 17, -(2**200 + 3), "seed", b"seed"):
    native, reference = NativeRandom(seed), random.Random(seed)
    assert native.getstate() == reference.getstate(), seed
    for i in range(3000):
        assert native.randint(-100, 400) == reference.randint(-100, 400), (seed, i)
        assert native.choice(range(7)) == reference.choice(range(7)), (seed, i)
        if i % 31 == 0:
            assert native.random() == reference.random()
            for bits in (0, 1, 31, 32, 33, 100):
                assert native.getrandbits(bits) == reference.getrandbits(bits)
            for args in ((10,), (2, 20, 3), (20, 2, -3), (0, 2**70)):
                assert native.randrange(*args) == reference.randrange(*args)
    assert native.getstate() == reference.getstate(), seed
    saved = reference.getstate()
    native.random()
    native.setstate(saved)
    assert native.random() == reference.random()
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_spec_cache_tracks_replacements(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
from dataclasses import replace
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState
spec = t.dylan_spec()
unit = FastUnitState(spec, spec.stats.hp, 40)
for stats in (replace(spec.stats, hp=450, attack=93, speed=8,
                      physical_defense=-15, magical_defense=32),
              replace(spec.stats, attack=12.5), spec.stats):
    updated = replace(spec, stats=stats, unit_id="changed")
    unit.spec = updated
    assert unit.spec is updated
    assert (unit.unit_id, unit.side, unit.character) == (
        updated.unit_id, updated.side, updated.character)
    assert (unit.base_hp, unit.base_attack, unit.base_speed,
            unit.physical_defense, unit.magical_defense, unit.base_critical_chance) == (
        stats.hp, stats.attack, stats.speed, stats.physical_defense,
        stats.magical_defense, stats.critical_chance)
    assert unit.effective_attack == stats.attack
    assert unit.effective_defenses == (stats.physical_defense, stats.magical_defense)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_compact_native_loop_does_not_dispatch_battle_methods(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import TEST_PROFILES
from runes import balanced_runes, equip_runes
from _twotone_cy_state import run_compact_battle_loop

factories = [getattr(t, n + "_spec") for n in
             "soul dawn dylan luna logan tsunade lily angel aurora shade".split()]
sets = "amplify recycle aftermath dark_matter eternal_sun thorns sharpness armored_assault unity".split()
rng = random.Random(817)
for seed in range(60):
    team = [equip_runes(f(), balanced_runes(rng.choices(sets, k=4), seed)).unit
            for f in rng.sample(factories, 4)]
    enemies = rng.choice([["tiger", "unicorn", "monkey", "slime"],
                          ["bear", "tiger", "goblin", "slime"], ["monkey"] * 5])
    profile = rng.choice(list(TEST_PROFILES.values()))
    battles = []
    for _ in range(2):
        b = Phase1Battle(team, phase1_enemies(enemies), seed=seed,
                         compact_events=True, minimal_events=True)
        b.action_rng = random.Random(seed + 1_000_003)
        b.target_rng = random.Random(seed + 2_000_033)
        b.tie_rng = random.Random(seed + 3_000_091)
        battles.append(b)
    a, b = battles
    expected = run_compact_battle_loop(a, profile, 10000, "highest_attack")
    def forbidden(*args, **kwargs):
        raise AssertionError("Native loop called a battle method")
    names = [n for n in dir(type(b)) if not n.startswith("__") and callable(getattr(type(b), n))]
    for name in names:
        setattr(b, name, forbidden)
    actual = run_compact_battle_loop(b, profile, 10000, "highest_attack")
    for name in names:
        delattr(b, name)
    assert actual == expected and a.state() == b.state(), seed
    assert a.events == b.events, seed
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_scheduling_matches_fraction_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
from dataclasses import replace
from fractions import Fraction
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, ready_turns_fast
rng = random.Random(237)
for _ in range(1000):
    units = {}
    state = []
    for i in range(rng.randint(2, 8)):
        speed = rng.randint(1, 100)
        spec = t.dylan_spec()
        spec = replace(spec, stats=replace(spec.stats, speed=speed))
        unit = FastUnitState(spec, 100, 40)
        progress = Fraction(rng.randint(-100, 99), rng.choice([100, 101, 2**25]))
        if progress >= 1:
            progress = Fraction(1, 2)
        unit.action_progress = progress
        units[i] = unit
        state.append((speed, progress))
    cycle = rng.randint(1, 100)
    elapsed, updated = t._advance_timeline(cycle, tuple(state))
    battle = SimpleNamespace(units=units, cycle_value=cycle, elapsed_cycles=Fraction(0),
                             active_actor_id=None, minimal_events=True, compact_events=True,
                             _omit_event=lambda: None)
    ready = ready_turns_fast(battle)
    assert battle.elapsed_cycles == elapsed
    assert tuple(u.action_progress for u in units.values()) == updated
    assert ready == [i for i, p in enumerate(updated) if p >= 1]
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_effect_records_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, _new_effect
FastUnitState(t.dylan_spec(), 100, 40)
cases = {
    "ExposedStackState": (2, "a", "b"),
    "VulnerabilityState": (20, 2, "a", "b"),
    "ShredState": ("physical", 25, 2, "a", "b", None),
    "TimedAttackBoostState": (25, 2, "a", "b", 3),
    "TimedCriticalBoostState": (2, "a", 3),
    "ShieldState": (40, "a", "b"),
    "TauntState": ("a", 25, 3, "b"),
    "ReflectState": ("a", 25, 2, "b", 3),
}
for name, args in cases.items():
    reference = getattr(t, name)(*args)
    native = _new_effect(name, *args)
    assert native.record() == vars(reference), name
    assert native == _new_effect(name, *args), name
    field = next(k for k, v in vars(reference).items() if type(v) is int)
    setattr(native, field, 17)
    setattr(reference, field, 17)
    assert native.record() == vars(reference), name
assert isinstance(_new_effect("ShieldState", 1.5, "a", "b"), t.ShieldState)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_timeline_matches_exact_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
from fractions import Fraction
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, advance_timeline_fast
FastUnitState(t.dylan_spec(), 100, 40)  # Initialize the reference engine.
rng = random.Random(171)
for _ in range(5000):
    state = tuple((rng.choice([1, 20, 35, 1000, 1001]),
                   Fraction(rng.randint(-10000, 10000), rng.choice([1, 100, 999, 2**30])))
                  for _ in range(rng.randint(1, 12)))
    cycle = rng.choice([1, 20, 100, 1000001])
    assert advance_timeline_fast(cycle, state) == t._advance_timeline(cycle, state), (cycle, state)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_hp_and_energy_storage_preserves_python_values(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
from fractions import Fraction
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, resolve_hit_fast

class SpecialInt(int):
    pass

unit = FastUnitState(t.dylan_spec(), 100, 40)
for field in ("current_hp", "energy"):
    for value in (0, 100, -(2**60), 2**60, 2**60 + 1, 10**100,
                  None, False, 3.5, Fraction(2, 3), SpecialInt(7), 42):
        setattr(unit, field, value)
        actual = getattr(unit, field)
        assert actual == value and type(actual) is type(value), (field, value, actual)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_native_policy_matches_reference_loop_and_random_streams(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
sys.path.insert(0, sys.argv[1])
import two_tone as t
from enemy_controller import Phase1Battle, phase1_enemies
from rating_runner import TEST_PROFILES, _run_battle_loop
from runes import balanced_runes, equip_runes
from _twotone_cy_state import run_compact_battle_loop

factories = [getattr(t, name + "_spec") for name in
             "soul dawn dylan luna logan tsunade lily angel aurora shade".split()]
sets = "amplify recycle aftermath dark_matter eternal_sun thorns sharpness armored_assault unity".split()
rng = random.Random(914)
for seed in range(200):
    team = [equip_runes(f(), balanced_runes(rng.choices(sets, k=4), seed)).unit
            for f in rng.sample(factories, 4)]
    enemies = rng.choice([["tiger", "unicorn", "monkey", "slime"],
                          ["bear", "tiger", "goblin", "slime"], ["monkey"] * 5])
    profile = rng.choice(list(TEST_PROFILES.values()))
    policy = rng.choice(["highest_attack", "other_ally", "lowest_energy"])
    battles = []
    for _ in range(2):
        b = Phase1Battle(team, phase1_enemies(enemies), seed=seed,
                         compact_events=True, minimal_events=True)
        b.action_rng = random.Random(seed + 1_000_003)
        b.target_rng = random.Random(seed + 2_000_033)
        b.tie_rng = random.Random(seed + 3_000_091)
        battles.append(b)
    a, b = battles
    expected = _run_battle_loop(a, profile, 10000, policy)
    actual = run_compact_battle_loop(b, profile, 10000, policy)
    assert actual == expected, seed
    assert a.state() == b.state(), seed
    assert a.events == b.events and a.sequence == b.sequence, seed
    for stream in ("rng", "action_rng", "target_rng", "tie_rng", "mechanic_rng", "critical_rng"):
        assert getattr(a, stream).getstate() == getattr(b, stream).getstate(), (seed, stream)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_compact_energy_matches_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
from dataclasses import replace
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, change_energy_fast

class Battle:
    _fast_state = False
    def __init__(self, uid):
        self.minimal_events = self.compact_events = True
        self._energy_ready_allies = {uid}
        self.events = []
    def _omit_event(self):
        self.events.append("omitted")

rng = random.Random(59)
for side in ("ally", "enemy"):
    for _ in range(1000):
        spec = replace(t.dylan_spec(), side=side, ultimate_cost=rng.choice([0, 80, 100, 200]))
        energy = rng.choice([0, spec.ultimate_cost, rng.randrange(250)])
        delta = rng.choice([-300, -100, -10, 0, 5, 10, 20, 300, 10**30])
        a, b = FastUnitState(spec, 100, energy), FastUnitState(spec, 100, energy)
        reference, native = Battle(spec.unit_id), Battle(spec.unit_id)
        t.Battle._change_energy(reference, a, delta, "test")
        change_energy_fast(native, b, delta, "test")
        assert (a.energy, reference._energy_ready_allies, reference.events) == (
            b.energy, native._energy_ready_allies, native.events)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_typed_hit_defense_matches_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import random, sys
from dataclasses import replace
sys.path.insert(0, sys.argv[1])
import two_tone as t
from _twotone_cy_state import FastUnitState, resolve_hit_fast
class Battle:
    _apply_defense = staticmethod(t.Battle._apply_defense)
    def _critical_damage(self, source, amount):
        return amount, False
rng = random.Random(812)
for _ in range(1500):
    a = replace(t.dylan_spec(), stats=t.Stats(100, rng.randint(0, 100), 4, 4, 20),
                defense_ignore_percent=rng.choice([0, 25, 100, 150, 12.5]),
                physical_penetration_percent=rng.choice([0, 25]))
    b = replace(t.luna_spec(), stats=t.Stats(1000, 20, rng.randint(-30, 70),
                                             rng.randint(-30, 70), 20))
    actor, target = FastUnitState(a, 100, 0), FastUnitState(b, 1000, 0)
    kind = rng.choice(["physical", "magical", "mixed", "mixed_true", "true"])
    raw = rng.choice([0, 1, 37, 1000, 10**20])
    expected, _ = Battle._apply_defense(actor, target, raw, kind)
    actual, _, _, applied, _ = resolve_hit_fast(Battle(), actor, target, raw, kind, "action")
    assert actual == expected, (kind, raw, actual, expected)
    assert applied == min(1000, expected)
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_compiled_state_matches_reference_fields_and_properties(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = r"""
import sys
sys.path.insert(0, sys.argv[1])
import _twotone_cy_state
import two_tone as t
assert t._FastUnitState is _twotone_cy_state.FastUnitState
from dataclasses import fields
spec = t.dylan_spec()
reference = t.UnitState(spec, 50, 40, follow_up_charges=5)
native = t._FastUnitState(spec, 50, 40, follow_up_charges=5)
for field in fields(reference):
    assert getattr(reference, field.name) == getattr(native, field.name), field.name
for unit in (reference, native):
    unit.attack_boost_percent = 25
    unit.speed_boost_percent = 50
    unit.slows.append({"percent": 25})
    unit.shred_effects.append(t.ShredState("both", 25, 2, "a", "b"))
    unit.vulnerability_effects.append(t.VulnerabilityState(12, 2, "a", "b"))
    unit.timed_critical_boosts.append(t.TimedCriticalBoostState(2, "a", 0))
for name in ("effective_attack", "effective_speed", "effective_defenses", "damage_attack",
             "effective_critical_chance", "vulnerability_percent", "alive"):
    assert getattr(reference, name) == getattr(native, name), name
"""
        subprocess.run([sys.executable, "-c", probe, str(directory / "lib")],
                       cwd=ROOT, check=True)

    def test_minimal_events_preserve_turn_and_resource_ids(self):
        from enemy_controller import Phase1Battle, phase1_enemies
        from two_tone import soul_spec
        battles = [Phase1Battle([soul_spec()], phase1_enemies(["monkey"]),
                                compact_events=True, minimal_events=minimal)
                   for minimal in (False, True)]
        ids = []
        for battle in battles:
            ready = battle.ready_turns()
            actor = ready[0]
            battle.start_turn(actor)
            battle._change_energy(battle.units["soul"], 10, "test.energy")
            battle._change_sp(1, "test.sp", "soul")
            battle.end_turn()
            ids.append(battle._emit("chance.rolled", "test.roll", actor, None, [],
                                    amount={"roll": 1}))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(battles[0].sequence, battles[1].sequence)
        self.assertEqual(len(battles[0].events), len(battles[1].events))
        self.assertEqual(battles[0].events[-1], battles[1].events[-1])

    def test_seeded_battles_match(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        env = dict(os.environ)
        env.pop("TWOTONE_DISABLE_NATIVE", None)
        def run(path):
            return subprocess.check_output(
                [sys.executable, "-c", PROBE, path], cwd=ROOT, env=env, text=True).strip()
        self.assertEqual(run("-"), run(str(directory / "lib")))

    def test_live_tuning_changes_match_reference(self):
        directory = build_directory()
        if not (directory / "ready").exists():
            self.skipTest("Cython build not available")
        probe = PROBE.replace(
            "for seed in range(100):",
            """for seed in range(30):
    t.CHARACTER_TUNING["shade"]["proc_boost"] = 10 + seed
    t.RUNE_TUNING["sharpness"]["critical_damage"] = 25 + seed""")
        env = dict(os.environ)
        env.pop("TWOTONE_DISABLE_NATIVE", None)
        def run(path):
            return subprocess.check_output(
                [sys.executable, "-c", probe, path], cwd=ROOT, env=env, text=True).strip()
        self.assertEqual(run("-"), run(str(directory / "lib")))


if __name__ == "__main__":
    unittest.main()
