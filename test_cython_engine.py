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
names = ("soul dawn dylan luna logan tsunade lily angel aurora shade").split()
factories = [getattr(t, name + "_spec") for name in names]
rng = random.Random(918)
digest = hashlib.sha256()
for seed in range(24):
    team = [factory() for factory in rng.sample(factories, 4)]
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


if __name__ == "__main__":
    unittest.main()
