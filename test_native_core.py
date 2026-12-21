"""Differential tests for the standalone C-only combat kernel."""
import importlib
from fractions import Fraction
import random
import sys
import unittest
from unittest.mock import patch

from cython_bootstrap import build_directory
import two_tone as reference


class NativeCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib = build_directory() / "lib"
        if not (lib.parent / "ready").exists():
            raise unittest.SkipTest("compiled core unavailable")
        sys.path.insert(0, str(lib))
        try:
            cls.module = importlib.import_module("_twotone_native_core")
            cls.core = cls.module.NativeCombatCore
        finally:
            sys.path.remove(str(lib))

    def test_hit_matches_reference_arithmetic_and_rng(self):
        rng = random.Random(412)
        kinds = ("physical", "magical", "mixed", "true", "mixed_true")
        for _ in range(500):
            seed = rng.randrange(100000)
            attack = rng.randrange(0, 101)
            physical, magical = rng.randrange(-30, 101), rng.randrange(-30, 101)
            vulnerability, fortified = rng.randrange(101), rng.randrange(76)
            chance = rng.randrange(401)
            ignore = rng.randrange(101)
            raw = rng.randrange(501)
            kind = rng.randrange(len(kinds))
            shields = [rng.randrange(1, 50) for _ in range(3)]
            core = self.core([
                dict(hp=1000, attack=attack, physical=0, magical=0, speed=20,
                     ally=True, critical_quarters=chance),
                dict(hp=1000, attack=0, physical=physical, magical=magical, speed=20,
                     ally=False, vulnerability=vulnerability, fortified=fortified,
                     shields=shields),
            ], 20, seed)
            factor = reference.defense_factor_for(attack, physical, magical, kinds[kind], ignore)
            damage = reference.round_ratio(raw * factor.numerator, factor.denominator)
            damage = reference.round_ratio(damage * (100 + vulnerability), 100)
            damage = reference.round_ratio(damage * (100 - min(50, fortified)), 100)
            critical = damage > 0 and (chance >= 400 or
                        (chance > 0 and random.Random(seed).randint(1, 400) <= chance))
            if critical:
                damage = reference.round_ratio(damage * 3, 2)
            remaining = damage
            pools = list(shields)
            while pools and remaining > 0:
                absorbed = min(remaining, pools[0])
                remaining -= absorbed
                pools[0] -= absorbed
                if not pools[0]:
                    pools.pop(0)
            applied = min(1000, remaining)
            self.assertEqual(core.hit(0, 1, raw, kind, ignore),
                             (damage, damage - remaining, applied, critical, applied == 1000))
            rows, _ = core.snapshot()
            self.assertEqual(rows[1]["hp"], 1000 - applied)
            self.assertEqual(rows[1]["shields"], pools)

    def test_exact_timeline_matches_reference(self):
        rng = random.Random(812)
        for _ in range(50):
            speeds = [rng.randrange(1, 101) for _ in range(6)]
            cycle = rng.randrange(1, 101)
            core = self.core([dict(hp=100, attack=10, physical=0, magical=0,
                                   speed=s, ally=i < 3)
                              for i, s in enumerate(speeds)], cycle, 0)
            progress = [Fraction(0)] * len(speeds)
            elapsed = Fraction(0)
            for _ in range(20):
                ready = [i for i, p in enumerate(progress) if p >= 1]
                if not ready:
                    dt, updated = reference._advance_timeline(cycle, tuple(zip(speeds, progress)))
                    elapsed += dt
                    progress = list(updated)
                    ready = [i for i, p in enumerate(progress) if p >= 1]
                self.assertEqual(core.advance(), ready)
                rows, clock = core.snapshot()
                self.assertEqual(Fraction(*clock), elapsed)
                self.assertEqual([Fraction(*r["progress"]) for r in rows], progress)
                chosen = rng.choice(ready)
                core.spend_turn(chosen)
                progress[chosen] -= 1

    def test_lily_slime_battles_match_reference(self):
        import rating_runner as runner
        # The reference runs with native unit state disabled, even if the
        # compiled extension happens to be importable in this process.
        for allies_count, enemies_count in ((1, 1), (1, 5), (2, 3), (4, 5)):
            allies = [reference.lily_spec(f"lily_{i}") for i in range(allies_count)]
            kinds = ["slime"] * enemies_count
            for profile in runner.TEST_PROFILES:
                for seed in range(20):
                    with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                            patch.object(reference, "_FastUnitState", None):
                        expected = runner.run_weighted_battle(
                            allies, kinds, profile, seed=seed, outcome_only=True)
                    with patch.object(runner, "_cy_state", object()):
                        result = runner._try_native_lily_enemies(
                            allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
                    self.assertIsNotNone(result)
                    self.assertEqual(result, (expected["outcome"], expected["completed_turns"]),
                                     (allies_count, enemies_count, profile, seed))

    def test_lily_mixed_grunts_match_reference(self):
        import rating_runner as runner
        for count in (1, 2, 4):
            allies = [reference.lily_spec(f"lily_{i}") for i in range(count)]
            for kinds in (["tiger", "unicorn", "bear"], ["bear"] * 4,
                          ["monkey", "goblin", "slime"], ["goblin"] * 5,
                          ["monkey"] * 5):
                for profile in runner.TEST_PROFILES:
                    for seed in range(12):
                        with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                                patch.object(reference, "_FastUnitState", None):
                            expected = runner.run_weighted_battle(
                                allies, kinds, profile, seed=seed, outcome_only=True)
                        with patch.object(runner, "_cy_state", object()):
                            result = runner._try_native_lily_enemies(
                                allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
                        self.assertEqual(result, (expected["outcome"], expected["completed_turns"]),
                                         (count, kinds, profile, seed))

    def test_dawn_lily_teams_match_reference(self):
        import rating_runner as runner
        for factories in ((reference.dawn_spec,), (reference.dawn_spec, reference.lily_spec),
                          (reference.lily_spec, reference.dawn_spec,
                           reference.dawn_spec, reference.lily_spec)):
            allies = [factory(str(i)) for i, factory in enumerate(factories)]
            for kinds in (["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]):
                for profile in runner.TEST_PROFILES:
                    for seed in range(20):
                        with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                                patch.object(reference, "_FastUnitState", None):
                            expected = runner.run_weighted_battle(
                                allies, kinds, profile, seed=seed, outcome_only=True)
                        with patch.object(runner, "_cy_state", object()):
                            actual = runner._try_native_lily_enemies(
                                allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
                        self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]),
                                         (factories, kinds, profile, seed))

    def test_permanent_runes_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(42)
        for seed in range(100):
            factories = [rng.choice((reference.dawn_spec, reference.lily_spec))
                         for _ in range(rng.randrange(1, 5))]
            allies = [equip_runes(factory(str(i)), [
                Rune(rng.choice(("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                                              "amplify", "recycle", "unity", "aftermath", "thorns")),
                     tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)]).unit
                for i, factory in enumerate(factories)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_tsunade_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(913)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        factories = (reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(150):
            chosen = [reference.tsunade_spec, *rng.choices(factories, k=3)]
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_angel_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(1901)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        factories = (reference.angel_spec, reference.tsunade_spec,
                     reference.dawn_spec, reference.lily_spec)
        for seed in range(150):
            chosen = [reference.angel_spec, *rng.choices(factories, k=3)]
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_soul_dylan_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(42)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        factories = (reference.soul_spec, reference.dylan_spec, reference.angel_spec,
                     reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(200):
            chosen = [factories[seed % 2], *rng.choices(factories, k=3)]
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_logan_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(44)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        others = (reference.soul_spec, reference.dylan_spec, reference.angel_spec,
                  reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(200):
            chosen = [reference.logan_spec, *rng.choices(others, k=rng.randrange(4))]
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_luna_ricochet_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(42)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        others = (reference.soul_spec, reference.dylan_spec, reference.logan_spec,
                  reference.angel_spec, reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(250):
            chosen = [reference.luna_spec, *rng.choices(others, k=3)]
            if any(chosen.count(f) > 1 for f in (reference.logan_spec, reference.luna_spec, reference.aurora_spec)):
                continue
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_aurora_glow_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(42)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        others = (reference.soul_spec, reference.dylan_spec, reference.logan_spec, reference.luna_spec,
                  reference.angel_spec, reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(250):
            chosen = [reference.aurora_spec, *rng.choices(others, k=3)]
            if any(chosen.count(f) > 1 for f in (reference.logan_spec, reference.luna_spec, reference.aurora_spec)):
                continue
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_shade_prison_mixed_teams_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(42)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        others = (reference.soul_spec, reference.dylan_spec, reference.logan_spec, reference.luna_spec, reference.aurora_spec,
                  reference.angel_spec, reference.tsunade_spec, reference.dawn_spec, reference.lily_spec)
        for seed in range(250):
            chosen = [reference.shade_spec, *rng.choices(others, k=3)]
            if any(chosen.count(f) > 1 for f in (reference.logan_spec, reference.luna_spec, reference.aurora_spec)):
                continue
            allies = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(chosen)]
            kinds = rng.choice((["monkey", "goblin", "slime"], ["tiger", "unicorn", "bear"]))
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(allies, kinds, profile, seed=seed,
                                                      outcome_only=True)
            with patch.object(runner, "_cy_state", object()):
                actual = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, 10000)
            self.assertEqual(actual, (expected["outcome"], expected["completed_turns"]), seed)

    def test_native_snapshots_match_reference(self):
        import rating_runner as runner
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(531)
        factories = (reference.lily_spec, reference.dawn_spec, reference.tsunade_spec,
                     reference.angel_spec, reference.soul_spec, reference.dylan_spec,
                     reference.logan_spec, reference.luna_spec, reference.aurora_spec, reference.shade_spec)
        sets = ("sharpness", "armored_assault", "eternal_sun", "dark_matter",
                "amplify", "recycle", "unity", "aftermath", "thorns")
        exported = 0
        for seed in range(200):
            allies = [rng.choice(factories)(str(i)) for i in range(rng.randrange(1, 5))]
            if any(sum(s.character == name for s in allies) > 1 for name in ("logan", "luna", "aurora", "shade")):
                continue
            if seed % 2:
                allies = [equip_runes(s, [Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3)))
                                          for _ in range(4)]).unit for s in allies]
            kinds = rng.choices(("monkey", "goblin", "slime", "tiger", "unicorn", "bear"), k=3)
            profile = rng.choice(list(runner.TEST_PROFILES))
            limit = rng.randrange(31)
            with patch.object(runner, "_cy_state", object()):
                native = runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES[profile], seed, limit, snapshot=True)
            if native is None:
                continue
            exported += 1
            with patch.object(runner, "_try_native_lily_enemies", return_value=None), \
                    patch.object(reference, "_FastUnitState", None):
                expected = runner.run_weighted_battle(
                    allies, kinds, profile, seed=seed, max_turns=limit, include_state=True)
            self.assertEqual(native, (expected["outcome"], expected["completed_turns"], expected["state"]), seed)
        self.assertGreater(exported, 20)

    def test_full_event_serializer_matches_reference(self):
        import rating_runner as runner
        for seed in range(20):
            allies = [reference.lily_spec(), reference.dawn_spec(), reference.shade_spec()]
            args = (allies, ["monkey", "goblin", "slime"], "balanced")
            with patch.object(reference, "_cy_state", None):
                expected = runner.run_weighted_battle(*args, seed=seed, include_events=True, include_state=True)
            actual = runner.run_weighted_battle(*args, seed=seed, include_events=True, include_state=True)
            self.assertEqual(actual, expected, seed)

    def test_full_event_battles_use_typed_state(self):
        import rating_runner as runner
        from enemy_controller import Phase1Battle, phase1_enemies
        from runes import Rune, equip_runes, STAT_NAMES
        rng = random.Random(912)
        factories = (reference.lily_spec, reference.dawn_spec, reference.tsunade_spec,
                     reference.angel_spec, reference.soul_spec, reference.dylan_spec,
                     reference.logan_spec, reference.luna_spec, reference.aurora_spec,
                     reference.shade_spec)
        sets = ("amplify", "recycle", "aftermath", "dark_matter", "eternal_sun",
                "thorns", "sharpness", "armored_assault", "unity")
        probe = Phase1Battle([reference.lily_spec()], phase1_enemies(["monkey"]))
        self.assertIsInstance(probe.units["lily"], reference._FastUnitState)
        for seed in range(75):
            team = [equip_runes(f(str(i)), [
                Rune(rng.choice(sets), tuple(rng.sample(STAT_NAMES, 3))) for _ in range(4)
            ]).unit for i, f in enumerate(rng.sample(factories, rng.randrange(1, 5)))]
            enemies = rng.choices(("monkey", "goblin", "slime", "tiger", "unicorn", "bear"), k=3)
            profile = rng.choice(list(runner.TEST_PROFILES))
            with patch.object(reference, "_FastUnitState", None), patch.object(reference, "_cy_state", None):
                expected = runner.run_weighted_battle(team, enemies, profile, seed=seed,
                                                       max_turns=40, include_events=True, include_state=True)
            actual = runner.run_weighted_battle(team, enemies, profile, seed=seed,
                                                max_turns=40, include_events=True, include_state=True)
            self.assertEqual(actual, expected, seed)

    def test_unsupported_rosters_use_reference(self):
        import rating_runner as runner
        with patch.object(runner, "_cy_state", object()):
            for allies, kinds in (([reference.shade_spec(), reference.shade_spec("second")], ["slime"]),
                                  ([reference.lily_spec()], ["unknown"]),
                                  ([reference.lily_spec()], [])):
                self.assertIsNone(runner._try_native_lily_enemies(
                    allies, kinds, runner.TEST_PROFILES["balanced"], 1, 100))


if __name__ == "__main__":
    unittest.main()
