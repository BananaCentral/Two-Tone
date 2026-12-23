"""Validate the equipment used by the Rust shortlist."""
import unittest

from rating_report import CHARACTER_FACTORIES
from reborn.native_engine import equipment
from rune_synergy import recommend_team


class BenchmarkLoadoutTests(unittest.TestCase):
    def test_recommended_team_has_four_legal_pieces_per_member(self):
        team = ("dawn", "dylan", "logan", "soul")
        loadouts = recommend_team(team)
        key = tuple((name, tuple(loadouts[name])) for name in team)
        gear = equipment(team, key, None)
        self.assertEqual(len(gear), len(team))
        for name, pieces in zip(team, gear):
            self.assertIn(name, CHARACTER_FACTORIES)
            self.assertEqual(len(pieces), 4)
            self.assertEqual(len({piece.stats[0] for piece in pieces}), 4)
            self.assertEqual(tuple(piece.set_id for piece in pieces), tuple(loadouts[name]))


if __name__ == "__main__":
    unittest.main()
