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
from runes import Rune
from fixture_runes import equip_fixture_runes as equip_runes
from battle_sequences import sequence_cases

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


def rune_skill_cases():
    rows = ["# set pieces actor_hp target_hp energy sp basic_amplification"]
    sets = ("amplify", "recycle", "aftermath", "unity", "dark_matter", "eternal_sun",
            "thorns", "sharpness", "armored_assault")
    for name in sets:
        for pieces in (2, 4):
            spec = legacy.dylan_spec()
            spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
            spec = equip_runes(spec, [Rune(name, ("hp", "attack", "speed", "physical_defense"))] * pieces).unit
            target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
            battle = legacy.Battle([spec], [target])
            actor = battle.units["dylan"]
            actor.action_progress = 1
            assert battle.start_turn("dylan")
            battle.act("dylan", "first_strike", "target")
            rows.append(f"{name} {pieces} {actor.current_hp} {battle.units['target'].current_hp} "
                        f"{actor.energy} {battle.skill_points} {actor.next_basic_amplification_percent}")
    return "\n".join(rows) + "\n"


def rune_rotation_cases():
    rows = ["# set pieces actor_hp target_hp shield energy sp amplification"]
    for name in ("amplify", "recycle", "aftermath", "unity", "dark_matter", "eternal_sun",
                 "thorns", "sharpness", "armored_assault"):
        for pieces in (2, 4):
            spec = legacy.dylan_spec()
            spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
            spec = equip_runes(spec, [Rune(name, ("hp", "attack", "speed", "physical_defense"))] * pieces).unit
            target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
            battle = legacy.Battle([spec], [target])
            actor = battle.units["dylan"]
            actor.action_progress = 1
            assert battle.start_turn("dylan")
            battle.act("dylan", "first_strike", "target")
            battle.skill_points = 0
            actor.action_progress = 1
            assert battle.start_turn("dylan")
            battle.act("dylan", "basic", "target")
            rows.append(f"{name} {pieces} {actor.current_hp} {battle.units['target'].current_hp} "
                        f"{sum(s.amount for s in actor.shields)} {actor.energy} {battle.skill_points} "
                        f"{actor.next_basic_amplification_percent}")
    return "\n".join(rows) + "\n"


def unity_cases():
    rows = ["# character pieces advances percent_quarters"]
    for name, action in (("dawn", "sponsor"), ("logan", "blood_shield")):
        for pieces in (2, 4):
            spec = equip_runes(getattr(legacy, name + "_spec")(),
                               [Rune("unity", ("hp", "attack", "speed", "physical_defense"))] * pieces).unit
            friend = legacy.UnitSpec("friend", "Friend", "ally", legacy.Stats(100, 20, 4, 6, 20, 0))
            target = legacy.enemy_spec("target", "Target", legacy.Stats(1000, 20, 4, 6, 20, 0))
            battle = legacy.Battle([spec, friend], [target])
            battle.units[name].action_progress = 1
            assert battle.start_turn(name)
            battle.act(name, action, "friend" if name == "dawn" else None)
            advances = [e for e in battle.events if e["event_type"] == "turn.progress_changed"
                        and e["mechanic_id"] == "rune.unity"]
            rows.append(f"{name} {pieces} {len(advances)} "
                        f"{int(advances[0]['amount']['action_advance_percent'] * 4) if advances else 0}")
    return "\n".join(rows) + "\n"


def thorns_cases():
    rows = ["# pieces shield_before defender_hp shield_after attacker_hp"]
    for pieces in (2, 4):
        for shield in (1, 4, 12, 20, 36, 60, 100):
            spec = equip_runes(legacy.dylan_spec(), [Rune("thorns", ("hp", "attack", "speed", "physical_defense"))] * pieces).unit
            enemy = legacy.enemy_spec("enemy", "Enemy", legacy.Stats(1000, 100, 4, 6, 20, 0))
            battle = legacy.Battle([spec], [enemy])
            battle.grant_shield("dylan", shield, "dylan")
            battle._attack(battle.units["enemy"], ["dylan"], "true", 4,
                           mechanic_id="enemy.test", distribution="full")
            defender = battle.units["dylan"]
            rows.append(f"{pieces} {shield} {defender.current_hp} "
                        f"{sum(s.amount for s in defender.shields)} {battle.units['enemy'].current_hp}")
    return "\n".join(rows) + "\n"


def sharpness_cases():
    rows = ["# pieces shade basics critical_quarters"]
    for pieces in (2, 4):
        for shade in (0, 1):
            for basics in (0, 1, 2, 4):
                spec = equip_runes(legacy.dylan_spec(), [Rune("sharpness", ("hp", "attack", "critical_chance", "physical_defense"))] * pieces).unit
                allies = [spec] + ([legacy.shade_spec()] if shade else [])
                target = legacy.enemy_spec("target", "Target", legacy.Stats(10000, 20, 4, 6, 20, 0))
                battle = legacy.Battle(allies, [target])
                battle.active_actor_id = "dylan"
                for _ in range(basics):
                    battle._basic(battle.units["dylan"], "target")
                rows.append(f"{pieces} {shade} {basics} {int(battle._critical_chance(battle.units['dylan']) * 4)}")
    return "\n".join(rows) + "\n"


def enemy_cases():
    class FailedPassive(random.Random):
        def randint(self, low, high):
            return high

    rows = ["# enemy action enemy_hp ally_hp vulnerability stun bleed attack_bonus"]
    for name in ("monkey", "goblin", "slime", "tiger", "unicorn", "bear"):
        actions = ["basic"]
        if name in ("tiger", "unicorn", "bear"):
            actions.append("special")
        if name == "bear":
            actions.append("ultimate")
        for action in actions:
            spec = getattr(enemy_controller, name + "_spec")()
            spec = replace(spec, stats=replace(spec.stats, critical_chance=0))
            ally = legacy.UnitSpec("ally", "Ally", "ally", legacy.Stats(1000, 20, 4, 6, 20, 0))
            battle = enemy_controller.Phase1Battle([ally], [spec])
            battle.rng = FailedPassive(2)
            actor, target = battle.units[name], battle.units["ally"]
            actor.current_hp = spec.stats.hp // 2
            battle.active_actor_id = name
            if action == "basic":
                battle._basic(actor, "ally")
            elif action == "special":
                battle.enemy_special(actor, "ally")
            else:
                battle.enemy_ultimate(actor)
            rows.append(f"{name} {action} {actor.current_hp} {target.current_hp} "
                        f"{target.vulnerability_percent} {target.stunned_turns} "
                        f"{len(target.bleed_stacks)} {actor.attack_boost_percent}")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for filename, contents in (("damage.txt", damage_cases()), ("defenses.txt", defense_cases()),
                               ("stats.txt", stat_cases()), ("basics.txt", basic_cases()),
                               ("skills.txt", skill_cases()), ("ultimates.txt", ultimate_cases()),
                               ("rotations.txt", rotation_cases()), ("rune_skills.txt", rune_skill_cases()),
                               ("enemies.txt", enemy_cases()), ("rune_rotations.txt", rune_rotation_cases()),
                               ("unity.txt", unity_cases()), ("thorns.txt", thorns_cases()),
                               ("sharpness.txt", sharpness_cases()), ("battles.txt", sequence_cases())):
        path = HERE / filename
        if args.check:
            if not path.exists() or path.read_text() != contents:
                raise SystemExit(f"Stale parity fixture: {path}")
        else:
            path.write_text(contents)


if __name__ == "__main__":
    main()
