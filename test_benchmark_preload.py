import unittest
from dataclasses import replace
from unittest.mock import patch

from enemy_controller import Phase1Battle, phase1_enemies
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES, run_weighted_battle
from two_tone import _prepare_rune_spec


class BenchmarkPreloadTests(unittest.TestCase):
    def test_minimal_timeline_preserves_combat_event_ids(self):
        battles = []

        def capture_battle(*args, **kwargs):
            battle = Phase1Battle(*args, **kwargs)
            battles.append(battle)
            return battle

        team = [CHARACTER_FACTORIES[name]() for name in ("dawn", "luna", "tsunade", "lily")]
        with patch("rating_runner.Phase1Battle", side_effect=capture_battle):
            for seed in (0, 7, 23):
                run_weighted_battle(team, PHASE1_LINEUPS["tiger_unicorn_monkey_goblin"],
                                    "balanced", seed=seed, include_events=True)
                run_weighted_battle(team, PHASE1_LINEUPS["tiger_unicorn_monkey_goblin"],
                                    "balanced", seed=seed, outcome_only=True)
                full, minimal = battles[-2:]
                keys = ("event_id", "event_type", "mechanic_id", "actor_id", "target_id")
                expected = [tuple(event[key] for key in keys) for event in full.events
                            if event["event_type"] in ("action.resolved", "health.damage", "chance.rolled")]
                actual = [tuple(event[key] for key in keys) for event in minimal.events.records]
                self.assertEqual(actual, expected)
                self.assertEqual(minimal.sequence, full.sequence)

    def test_enemy_specs_are_reused_without_sharing_list_state(self):
        first = phase1_enemies(("tiger", "monkey"))
        second = phase1_enemies(("tiger", "monkey"))
        self.assertIs(first[0], second[0])
        first.clear()
        self.assertEqual(len(second), 2)

    def test_rune_preparation_respects_tuning_and_disabled_mechanics(self):
        spec = replace(CHARACTER_FACTORIES["dylan"](),
                       rune_set_strengths=(("sharpness", 100), ("eternal_sun", 100)))
        prepared, reduction = _prepare_rune_spec(spec, 50)
        self.assertEqual(prepared.stats.critical_chance, 15)
        self.assertEqual(reduction, 10)
        self.assertNotEqual(_prepare_rune_spec(spec, 25)[0].stats.critical_chance, 15)
        disabled = replace(spec, disabled_mechanics=("rune.sharpness", "rune.eternal_sun"))
        self.assertEqual(_prepare_rune_spec(disabled, 50), (disabled, None))

    def test_minimal_battles_match_full_events_and_state(self):
        names = tuple(CHARACTER_FACTORIES)
        runes = ("thorns", "amplify", "aftermath", "eternal_sun")
        for offset in (0, 2, 5, 7):
            team = [replace(CHARACTER_FACTORIES[names[(offset + i) % len(names)]](),
                            rune_set_strengths=((runes[i], 100),)) for i in range(4)]
            for lineup in ("monkeys", "tiger_unicorn_monkey_goblin",
                           "bear_unicorn_goblin_slime"):
                for profile in TEST_PROFILES:
                    with self.subTest(offset=offset, lineup=lineup, profile=profile):
                        kwargs = dict(seed=offset + 17, include_state=True)
                        full = run_weighted_battle(team, PHASE1_LINEUPS[lineup], profile,
                                                   include_events=True, **kwargs)
                        minimal = run_weighted_battle(team, PHASE1_LINEUPS[lineup], profile,
                                                      outcome_only=True, **kwargs)
                        for key in ("outcome", "completed_turns", "state"):
                            self.assertEqual(minimal[key], full[key])
                        self.assertTrue(full["events"])


if __name__ == "__main__":
    unittest.main()
