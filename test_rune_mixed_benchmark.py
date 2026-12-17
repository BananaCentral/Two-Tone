import unittest

from rune_mixed_benchmark import configurations, _group, MIXED_ELIGIBLE
from rating_report import PHASE1_LINEUPS


class MixedRuneBenchmarkTests(unittest.TestCase):
    def test_configurations_are_legal(self):
        configs = list(configurations())
        self.assertEqual(len(configs), len({key for key, _, _ in configs}))
        self.assertTrue(any(wearer == "tsunade" and sets for _, wearer, sets in configs))
        self.assertEqual(sum(len(set(sets)) == 2 for _, _, sets in configs),
                         sum(len(sets) * (len(sets) - 1) // 2 for sets in
                             ([name for name, wearers in MIXED_ELIGIBLE.items() if wearer in wearers]
                              for wearer in {wearer for _, wearer, _ in configs})))
        for _, wearer, sets in configs[1:]:
            if not sets:
                continue
            self.assertEqual(len(sets), 4)
            for name in set(sets):
                self.assertIn(wearer, MIXED_ELIGIBLE[name])
                self.assertIn(sets.count(name), (2, 4))

    def test_paired_group_is_reproducible(self):
        job = (("soul.amplify+recycle", "soul",
                ("amplify", "amplify", "recycle", "recycle")),
               "monkeys", PHASE1_LINEUPS["monkeys"], "balanced", (0, 1))
        self.assertEqual(_group(job), _group(job))


if __name__ == "__main__":
    unittest.main()
