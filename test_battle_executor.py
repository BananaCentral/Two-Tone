import unittest
from fractions import Fraction

from battle_executor import BattleExecutor
from rating_report import evaluate_team
from rating_runner import DEFAULT_SEEDS, run_weighted_battle
from rune_benchmark import run_rune_benchmark
from two_tone import dawn_spec, dylan_spec, luna_spec, soul_spec, round_ratio, round_value


class BattleExecutorTests(unittest.TestCase):
    def test_exact_rounding(self):
        for numerator in range(-100, 101):
            for denominator in range(1, 21):
                value = Fraction(numerator, denominator)
                expected = (2 * abs(value.numerator) + value.denominator) // (2 * value.denominator)
                if value < 0:
                    expected = -expected
                self.assertEqual(round_ratio(numerator, denominator), expected)
                self.assertEqual(round_value(value), expected)
        self.assertEqual(round_value(42), 42)
        with self.assertRaises(ValueError):
            round_ratio(1, 0)

    def test_parallel_preserves_hpi_and_full_event_traces(self):
        team = [soul_spec(), dawn_spec(), dylan_spec(), luna_spec()]
        enemies = ("bear", "tiger", "unicorn")
        seeds = [7, 2, 11]
        with BattleExecutor(2) as executor:
            actual = executor.weighted(team, enemies, "balanced", seeds, include_events=True)
            reference = executor.reference(enemies, "balanced", seeds)
        expected = [run_weighted_battle(team, enemies, "balanced", seed=seed, include_events=True)
                    for seed in seeds]
        self.assertEqual(actual, expected)
        with BattleExecutor(1) as executor:
            self.assertEqual(reference, executor.reference(enemies, "balanced", seeds))

    def test_parallel_reports_match_serial(self):
        team = [soul_spec(), dawn_spec(), dylan_spec(), luna_spec()]
        lineups = {"grunts": ("monkey",) * 5, "boss": ("bear", "slime", "goblin")}
        self.assertEqual(evaluate_team(team, lineups, range(2), workers=1),
                         evaluate_team(team, lineups, range(2), workers=2))
        self.assertEqual(run_rune_benchmark(range(1), workers=1),
                         run_rune_benchmark(range(1), workers=2))

    def test_default_seed_standard(self):
        self.assertEqual(DEFAULT_SEEDS, tuple(range(50)))

    def test_invalid_workers(self):
        with self.assertRaises(ValueError):
            BattleExecutor(0)


if __name__ == "__main__":
    unittest.main()
