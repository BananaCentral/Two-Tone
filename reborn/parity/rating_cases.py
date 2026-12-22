"""Generate fixed-roll rating cases for investigating policy differences."""
import argparse
import os
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["TWOTONE_DISABLE_NATIVE"] = "1"
import enemy_controller
import rating_runner
from rating_report import CHARACTER_FACTORIES
from policy_probe import TEAMS, ENCOUNTERS, PHASE1_LINEUPS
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


def cases():
    lines = ["# character enemy profile roll outcome turns"]
    for name, factory in CHARACTER_FACTORIES.items():
        for enemy in ("monkey", "tiger", "bear"):
            for profile, weights in rating_runner.TEST_PROFILES.items():
                for roll in (0, 24, 25, 39, 40, 49, 50, 74, 75, 89, 99, 399):
                    battle = enemy_controller.Phase1Battle(
                        [factory()], enemy_controller.phase1_enemies((enemy,)),
                        seed=0, compact_events=True, minimal_events=True)
                    battle.rng = battle.critical_rng = battle.mechanic_rng = FixedRoll(roll)
                    battle.action_rng = battle.target_rng = battle.tie_rng = FixedRoll(roll)
                    turns = rating_runner._run_battle_loop(battle, weights, 500, "highest_attack")
                    outcome = {"ally_victory": "win", "enemy_victory": "loss"}.get(battle.outcome, "limit")
                    lines.append(f"{name} {enemy} {profile} {roll} {outcome} {turns}")
    return "\n".join(lines) + "\n"


def team_cases():
    lines = ["# team encounter profile roll outcome turns"]
    equipment = [Rune(s, ("hp", "attack", "speed", "physical_defense"))
                 for s in ("sharpness", "sharpness", "thorns", "thorns")]
    for ti, team in enumerate(TEAMS):
        allies = [equip_runes(CHARACTER_FACTORIES[n](), equipment).unit for n in team]
        for ei, encounter in enumerate(ENCOUNTERS[1:]):
            for profile, weights in rating_runner.TEST_PROFILES.items():
                for roll in (0, 24, 25, 39, 40, 49, 50, 74, 75, 89, 99, 399):
                    battle = enemy_controller.Phase1Battle(
                        allies, enemy_controller.phase1_enemies(PHASE1_LINEUPS[encounter]),
                        seed=0, compact_events=True, minimal_events=True)
                    battle.rng = battle.critical_rng = battle.mechanic_rng = FixedRoll(roll)
                    battle.action_rng = battle.target_rng = battle.tie_rng = FixedRoll(roll)
                    turns = rating_runner._run_battle_loop(battle, weights, 500, "highest_attack")
                    outcome = {"ally_victory": "win", "enemy_victory": "loss"}.get(battle.outcome, "limit")
                    lines.append(f"{ti} {ei} {profile} {roll} {outcome} {turns}")
    return "\n".join(lines) + "\n"


def formation_cases():
    lines = ["# formation profile roll outcome turns"]
    allies = [CHARACTER_FACTORIES[n]() for n in TEAMS[0]]
    for label, lineup in PHASE1_LINEUPS.items():
        for profile, weights in rating_runner.TEST_PROFILES.items():
            for roll in (0, 24, 25, 39, 40, 49, 50, 74, 75, 89, 99, 399):
                battle = enemy_controller.Phase1Battle(
                    allies, enemy_controller.phase1_enemies(lineup), seed=0,
                    compact_events=True, minimal_events=True)
                battle.rng = battle.critical_rng = battle.mechanic_rng = FixedRoll(roll)
                battle.action_rng = battle.target_rng = battle.tie_rng = FixedRoll(roll)
                turns = rating_runner._run_battle_loop(battle, weights, 500, "highest_attack")
                outcome = {"ally_victory": "win", "enemy_victory": "loss"}.get(battle.outcome, "limit")
                lines.append(f"{label} {profile} {roll} {outcome} {turns}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for filename, content in (("rating_cases.txt", cases()), ("rating_team_cases.txt", team_cases()),
                              ("rating_formation_cases.txt", formation_cases())):
        path = Path(__file__).with_name(filename)
        if args.check:
            if path.read_text() != content:
                raise SystemExit("Rating fixtures are out of date")
        else:
            path.write_text(content)
