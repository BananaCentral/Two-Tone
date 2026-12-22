"""Scripted policy and constant rolls for turn-by-turn legacy comparisons."""
import random
from dataclasses import replace

import two_tone as legacy
import enemy_controller
from runes import Rune
from fixture_runes import equip_fixture_runes as equip_runes


class FixedRoll(random.Random):
    def __init__(self, value):
        super().__init__(0)
        self.value = value

    def randint(self, low, high):
        return low + self.value % (high - low + 1)

    def choice(self, values):
        return values[self.value % len(values)]


def sequence_cases():
    rows = ["# scenario roll step actor ally_sp | per unit: hp shield energy stun vulnerability"]
    for scenario in ("strikes", "support", "reactions", "tempo"):
        for roll in (0, 60, 89, 99, 399):
            if scenario == "strikes":
                allies = [legacy.dylan_spec(), legacy.lily_spec()]
                enemies = [enemy_controller.monkey_spec(), enemy_controller.slime_spec()]
            elif scenario == "support":
                allies = [legacy.dawn_spec(), legacy.logan_spec()]
                allies = [replace(s, stats=replace(s.stats, hp=s.stats.hp * 6)) for s in allies]
                allies = [equip_runes(allies[0], [Rune("dark_matter", ("hp", "attack", "speed", "physical_defense"))] * 2).unit,
                          equip_runes(allies[1], [Rune("unity", ("hp", "attack", "speed", "physical_defense"))] * 2).unit]
                enemies = [enemy_controller.tiger_spec(), enemy_controller.bear_spec()]
            elif scenario == "reactions":
                allies = [legacy.soul_spec(), legacy.luna_spec(), legacy.shade_spec(), legacy.aurora_spec()]
                allies = [replace(s, stats=replace(s.stats, hp=s.stats.hp * 6)) for s in allies]
                allies[1] = equip_runes(allies[1], [Rune("aftermath", ("hp", "attack", "speed", "physical_defense"))] * 2 +
                                        [Rune("sharpness", ("hp", "attack", "speed", "physical_defense"))] * 2).unit
                allies[2] = equip_runes(allies[2], [Rune("thorns", ("hp", "attack", "speed", "physical_defense"))] * 2 +
                                        [Rune("eternal_sun", ("hp", "attack", "speed", "physical_defense"))] * 2).unit
                enemies = [enemy_controller.bear_spec(), enemy_controller.unicorn_spec(),
                           enemy_controller.slime_spec(), enemy_controller.tiger_spec()]
            else:
                allies = [legacy.tsunade_spec(), legacy.angel_spec(), legacy.lily_spec(), legacy.dylan_spec()]
                allies = [replace(s, stats=replace(s.stats, hp=s.stats.hp * 6)) for s in allies]
                allies[0] = equip_runes(allies[0], [Rune("recycle", ("hp", "attack", "speed", "physical_defense"))] * 2 +
                                        [Rune("amplify", ("hp", "attack", "speed", "physical_defense"))] * 2).unit
                allies[1] = equip_runes(allies[1], [Rune("eternal_sun", ("hp", "attack", "speed", "physical_defense"))] * 2).unit
                allies[2] = equip_runes(allies[2], [Rune("aftermath", ("hp", "attack", "speed", "physical_defense"))] * 2).unit
                enemies = [enemy_controller.goblin_spec(), enemy_controller.monkey_spec(),
                           enemy_controller.unicorn_spec(), enemy_controller.bear_spec()]
            if scenario == "strikes":
                allies = [replace(s, stats=replace(s.stats, hp=s.stats.hp * 6)) for s in allies]
            enemies = [replace(s, stats=replace(s.stats, hp=s.stats.hp * 6)) for s in enemies]
            battle = enemy_controller.Phase1Battle(allies, enemies)
            battle.rng = battle.critical_rng = battle.mechanic_rng = FixedRoll(roll)
            ids = [s.unit_id for s in allies + enemies]

            def pick(values):
                return values[roll % len(values)]

            for step in range(1, 121):
                event_start = len(battle.events)
                for spec in allies:
                    actor = battle.units[spec.unit_id]
                    if not actor.alive or actor.stunned_turns or actor.energy < actor.spec.ultimate_cost:
                        continue
                    if not battle._living_ids("enemy"):
                        break
                    friends = [u for u in battle._living_ids("ally") if u != spec.unit_id]
                    if spec.character == "dawn" and not friends:
                        continue
                    battle._ultimate(actor, pick(friends) if spec.character == "dawn" else None)
                if not battle._living_ids("ally") or not battle._living_ids("enemy"):
                    break
                uid = battle.ready_turns()[0]
                actor = battle.units[uid]
                if actor.spec.side == "enemy":
                    enemy_controller.run_enemy_turn(battle, uid)
                elif battle.start_turn(uid):
                    foes = battle._living_ids("enemy")
                    friends = [u for u in battle._living_ids("ally") if u != uid]
                    kind = actor.spec.character
                    if kind == "dawn" and battle.skill_points and friends:
                        battle.act(uid, "sponsor", pick(friends))
                    elif kind == "logan" and battle.skill_points and battle._can_blood_shield(actor):
                        battle.act(uid, "blood_shield")
                    elif kind == "dylan" and battle.skill_points:
                        battle.act(uid, "first_strike", pick(foes))
                    elif kind == "lily" and battle.skill_points:
                        battle.act(uid, "arcane_acid")
                    elif kind == "soul":
                        for _ in range(min(5, battle.skill_points)):
                            battle.act(uid, "enhance")
                        battle.act(uid, "basic", pick(foes))
                    elif kind == "luna" and battle.skill_points:
                        battle.act(uid, "exposed")
                    elif kind == "shade" and (actor.desolated_prison_turns or
                            (battle.skill_points and any(battle.units[u].current_hp < battle.units[u].spec.stats.hp or
                             battle.units[u].energy < battle.units[u].spec.ultimate_cost for u in friends))):
                        battle.act(uid, "eclipse")
                    elif kind == "aurora" and (actor.cosmic_veil_stacks or battle.skill_points):
                        battle.act(uid, "radiant_glow")
                    elif kind == "tsunade" and battle.skill_points:
                        battle.act(uid, "body_slam", pick(foes))
                    elif kind == "angel" and battle.skill_points:
                        battle.act(uid, "tidal_wave", pick(foes))
                    else:
                        battle.act(uid, "basic", pick(foes))
                values = []
                progress = []
                for unit_id in ids:
                    unit = battle.units[unit_id]
                    values.extend((unit.current_hp, sum(s.amount for s in unit.shields), unit.energy,
                                   unit.stunned_turns, unit.vulnerability_percent))
                    value = unit.action_progress if unit.alive else 0
                    progress.append(f"{value.numerator}/{value.denominator}")
                hits = [f"{ids.index(e['actor_id'])}:{ids.index(e['target_id'])}:"
                        f"{e['amount']['applied']}:{e['amount']['shield_absorbed']}"
                        for e in battle.events[event_start:] if e["event_type"] == "health.damage"
                        and e.get("multiplier_quarters") is not None]
                statuses = []
                for unit_id in ids:
                    unit = battle.units[unit_id]
                    statuses.extend((unit.follow_up_charges, unit.enhance_stacks,
                        unit.next_basic_amplification_percent, unit.meteor_shower_charges,
                        unit.cosmic_veil_stacks, unit.tidal_wave_mode,
                        unit.empowered_hydration_turns, unit.prismatic_field_turns,
                        unit.desolated_prison_turns, len(unit.exposed_stacks),
                        len(unit.timed_critical_boosts), sum(s.percent for s in unit.shred_effects),
                        max((t.remaining_turns for t in unit.taunts), default=0)))
                rows.append(" ".join(map(str, (scenario, roll, step, ids.index(uid), battle.skill_points, *values)))
                            + " | " + " ".join(progress) + " | " + (" ".join(hits) or "-")
                            + " | " + " ".join(map(str, statuses)))
            outcome = ("ally" if not battle._living_ids("enemy") else
                       "enemy" if not battle._living_ids("ally") else "limit")
            rows.append(f"# end {scenario} {roll} {outcome}")
    return "\n".join(rows) + "\n"
