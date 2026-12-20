"""Regression checks for cold-run setup and combat shortcuts."""
from dataclasses import replace
from itertools import combinations
import unittest

from enemy_controller import Phase1Battle, phase1_enemies
from rating_report import CHARACTER_FACTORIES, PHASE1_LINEUPS
from rating_runner import TEST_PROFILES, run_weighted_battle
from rune_shortlist_benchmark import _equipped_team, _battle_values
from rune_synergy import stat_shortlist, synergy_runes
from runes import Rune, equip_runes
from content_tags import CHARACTERS, suggest_teams, synergy_links
from two_tone import _CombatHistory, _OMITTED_EVENT


class ColdRunOptimizationTests(unittest.TestCase):
    def test_sparse_history_preserves_positions_and_slices(self):
        history = _CombatHistory()
        first = {"event_id": "evt_00002"}
        second = {"event_id": "evt_00004"}
        history.omit()
        history.append(first)
        history.omit()
        history.append(second)
        self.assertEqual(len(history), 4)
        self.assertEqual(history[:], [_OMITTED_EVENT, first, _OMITTED_EVENT, second])
        self.assertEqual(history[-1], second)
        self.assertEqual(list(history.iter_from(2)), [second])
        with self.assertRaises(IndexError):
            _ = history[4]

    def test_formation_links_match_uncached_reference(self):
        roster = tuple(sorted(CHARACTERS))[:7]
        for row in suggest_teams(size=4, candidates=roster):
            links = synergy_links(row["team"])
            self.assertEqual(row["links"], links)
            self.assertEqual(row["score"], len(links))
        self.assertEqual(len(suggest_teams(size=4, candidates=roster)),
                         len(list(combinations(roster, 4))))

    def test_equipment_matches_per_piece_reference(self):
        team = ("dawn", "soul", "logan", "shade")
        sets = ("sharpness", "sharpness", "thorns", "thorns")
        loadouts = tuple((name, sets) for name in team)
        layout = stat_shortlist("soul", 3, sets=sets, team=team)[1][1]
        for override in (None, ("soul", layout)):
            actual = _equipped_team(team, loadouts, override)
            for seed in (0, 1, 7, 20):
                expected = []
                for name in team:
                    runes = ([Rune(s, t) for s, t in zip(sets, layout)]
                             if override and name == override[0]
                             else synergy_runes(name, sets, seed, team=team))
                    expected.append(equip_runes(CHARACTER_FACTORIES[name](), runes).unit)
                self.assertEqual(actual, tuple(expected))

    def test_batched_outcomes_match_detailed_battles(self):
        team = ("dylan", "logan", "luna", "soul")
        loadouts = {name: ("thorns", "thorns", "sharpness", "sharpness") for name in team}
        allies = _equipped_team(team, tuple(loadouts.items()), None)
        for label in ("monkeys", "bear_unicorn_goblin_slime"):
            for profile in TEST_PROFILES:
                seeds = (0, 1, 7)
                expected = [run_weighted_battle(allies, PHASE1_LINEUPS[label], profile,
                                               seed=s)["outcome"] == "ally_victory"
                            for s in seeds]
                self.assertEqual(_battle_values(team, loadouts, None, label, profile, seeds),
                                 expected)

    def test_active_runes_respect_disabled_and_duplicate_entries(self):
        spec = replace(CHARACTER_FACTORIES["dylan"](),
                       rune_set_strengths=(("thorns", 100), ("thorns", 25),
                                           ("sharpness", 50), ("amplify", 100)),
                       disabled_mechanics=("rune.amplify",))
        self.assertEqual(spec._active_runes, frozenset(("sharpness",)))
        battle = Phase1Battle([spec], phase1_enemies(("monkey",)))
        self.assertFalse(battle._rune_ready(battle.units["dylan"], "thorns"))
        self.assertFalse(battle._rune_ready(battle.units["dylan"], "amplify"))
        self.assertTrue(battle._rune_ready(battle.units["dylan"], "sharpness"))


if __name__ == "__main__":
    unittest.main()
