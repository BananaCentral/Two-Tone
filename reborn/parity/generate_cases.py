"""Generate deterministic parity fixtures from the pure Python legacy rules."""
import argparse
from dataclasses import replace
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["TWOTONE_DISABLE_NATIVE"] = "1"

import two_tone as legacy
import enemy_controller

HERE = Path(__file__).resolve().parent


def damage_cases():
    rng = random.Random(82491)
    kinds = ("physical", "magical", "mixed", "mixed_true", "true")
    rows = ["# raw attack physical magical kind ignore expected"]
    for _ in range(2000):
        raw, attack = rng.randrange(501), rng.randrange(101)
        physical, magical = rng.randrange(-40, 101), rng.randrange(-40, 101)
        kind, ignore = rng.choice(kinds), rng.choice((0, 25, 50, 100))
        factor = legacy.defense_factor_for(attack, physical, magical, kind, ignore)
        expected = legacy.round_ratio(raw * factor.numerator, factor.denominator)
        rows.append(f"{raw} {attack} {physical} {magical} {kind} {ignore} {expected}")
    return "\n".join(rows) + "\n"


def defense_cases():
    rng = random.Random(412)
    rows = ["# physical magical physical_shred magical_shred lily expected_physical expected_magical"]
    for _ in range(1000):
        p, m = rng.randrange(-20, 51), rng.randrange(-20, 51)
        ps, ms = rng.choice((0, 25, 50, 75, 100, 125)), rng.choice((0, 25, 50, 75, 100, 125))
        lily = rng.randrange(2)
        a, b = legacy.shredded_defense(p, ps), legacy.shredded_defense(m, ms)
        a, b = legacy.penetrated_defenses(p, m, a, b, 0, 25 if lily else 0)
        rows.append(f"{p} {m} {ps} {ms} {lily} {a} {b}")
    return "\n".join(rows) + "\n"


def stat_cases():
    names = ("soul", "dawn", "dylan", "luna", "logan", "lily", "tsunade", "angel", "aurora", "shade")
    rows = ["# name hp attack physical magical speed crit_quarters ultimate_cost"]
    for name in names:
        spec = getattr(legacy, name + "_spec")()
        s = spec.stats
        rows.append(f"{name} {s.hp} {s.attack} {s.physical_defense} {s.magical_defense} "
                    f"{s.speed} {round(s.critical_chance * 4)} {spec.ultimate_cost}")
    for name in ("monkey", "goblin", "slime", "tiger", "unicorn", "bear"):
        spec = getattr(enemy_controller, name + "_spec")()
        s = spec.stats
        speed = legacy.round_ratio(s.speed * (100 + spec.starting_speed_boost_percent), 100)
        rows.append(f"{name} {s.hp} {s.attack} {s.physical_defense} {s.magical_defense} "
                    f"{speed} {round(s.critical_chance * 4)} {spec.ultimate_cost}")
    return "\n".join(rows) + "\n"


def basic_cases():
    rows = ["# name actor_hp target_hp actor_shield target_shield energy sp"]
    for name in ("soul", "dawn", "dylan", "luna", "logan", "lily", "tsunade", "angel", "aurora", "shade"):
        spec = getattr(legacy, name + "_spec")()
        spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
        target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
        battle = legacy.Battle([spec], [target])
        battle.skill_points = 0
        battle.active_actor_id = name
        battle._basic(battle.units[name], "target")
        actor, target = battle.units[name], battle.units["target"]
        rows.append(f"{name} {actor.current_hp} {target.current_hp} "
                    f"{sum(s.amount for s in actor.shields)} {sum(s.amount for s in target.shields)} "
                    f"{actor.energy} {battle.skill_points}")
    return "\n".join(rows) + "\n"


def skill_cases():
    skills = {"dylan": ("_first_strike", True), "luna": ("_luna_exposed", False),
              "logan": ("_blood_shield", False), "lily": ("_arcane_acid", False),
              "tsunade": ("_body_slam", True), "angel": ("_tidal_wave", True),
              "aurora": ("_radiant_glow", False), "shade": ("_shade_eclipse", False)}
    rows = ["# name actor_hp target_hp actor_shield target_shield energy sp"]
    for name, (method, needs_target) in skills.items():
        spec = getattr(legacy, name + "_spec")()
        spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
        target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
        battle = legacy.Battle([spec], [target])
        battle.skill_points = 3
        actor, target = battle.units[name], battle.units["target"]
        getattr(battle, method)(actor, *(["target"] if needs_target else []))
        rows.append(f"{name} {actor.current_hp} {target.current_hp} "
                    f"{sum(s.amount for s in actor.shields)} {sum(s.amount for s in target.shields)} "
                    f"{actor.energy} {battle.skill_points}")
    return "\n".join(rows) + "\n"


def ultimate_cases():
    rows = ["# name actor_hp ally_hp target_hp actor_energy ally_energy sp"]
    for name in ("soul", "dawn", "dylan", "luna", "logan", "lily", "tsunade", "angel", "aurora", "shade"):
        spec = getattr(legacy, name + "_spec")()
        spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
        friend = legacy.UnitSpec("friend", "Friend", "ally", legacy.Stats(100, 20, 4, 6, 20, 0))
        target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
        battle = legacy.Battle([spec, friend], [target])
        battle.skill_points = 3
        actor, friend, target = battle.units[name], battle.units["friend"], battle.units["target"]
        actor.energy = spec.ultimate_cost
        friend.current_hp = 50
        battle._ultimate(actor, "friend" if name == "dawn" else None)
        rows.append(f"{name} {actor.current_hp} {friend.current_hp} {target.current_hp} "
                    f"{actor.energy} {friend.energy} {battle.skill_points}")
    return "\n".join(rows) + "\n"


def rotation_cases():
    rows = ["# name actor_energy ally_amplification target_hp sp"]
    for name in ("soul", "dawn"):
        spec = getattr(legacy, name + "_spec")()
        spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
        friend = legacy.UnitSpec("friend", "Friend", "ally", legacy.Stats(100, 20, 4, 6, 20, 0))
        target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
        battle = legacy.Battle([spec, friend], [target])
        battle.max_skill_points = 7
        battle.skill_points = 7
        actor = battle.units[name]
        battle.active_actor_id = name
        if name == "soul":
            for _ in range(5):
                battle._enhance(actor)
            battle._basic(actor, "target")
        else:
            battle._sponsor(actor, "friend")
        rows.append(f"{name} {actor.energy} {battle.units['friend'].next_basic_amplification_percent} "
                    f"{battle.units['target'].current_hp} {battle.skill_points}")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for filename, contents in (("damage.txt", damage_cases()), ("defenses.txt", defense_cases()),
                               ("stats.txt", stat_cases()), ("basics.txt", basic_cases()),
                               ("skills.txt", skill_cases()), ("ultimates.txt", ultimate_cases()),
                               ("rotations.txt", rotation_cases())):
        path = HERE / filename
        if args.check:
            if not path.exists() or path.read_text() != contents:
                raise SystemExit(f"Stale parity fixture: {path}")
        else:
            path.write_text(contents)


if __name__ == "__main__":
    main()
