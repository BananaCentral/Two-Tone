import unittest

from content_tags import (CATALOG, CHARACTERS, ENEMIES, RUNES, find_content,
                          get_profile, suggest_teams)
from enemy_controller import phase1_enemies
from rating_report import CHARACTER_FACTORIES
from runes import Rune
from two_tone import enemy_spec, Stats


class ContentTagTests(unittest.TestCase):
    def test_registry_covers_simulated_roster(self):
        self.assertEqual(set(CHARACTERS), set(CHARACTER_FACTORIES))
        enemies = phase1_enemies(("monkey", "goblin", "slime", "tiger", "unicorn", "bear"))
        self.assertEqual(set(ENEMIES), {u.character for u in enemies})
        for unit in [factory() for factory in CHARACTER_FACTORIES.values()] + enemies:
            self.assertTrue(unit.content_tags)
            self.assertLessEqual(unit.content_tags, CATALOG.keys())
        for profile in RUNES.values():
            self.assertLessEqual(profile.tags, CATALOG.keys())
        self.assertFalse(enemy_spec("x", "X", Stats(100, 20, 4, 4, 20)).content_tags)

    def test_dawn_and_rune_queries(self):
        dawn = get_profile("character", "dawn")
        self.assertLessEqual({"role.support", "support.buffer", "buff.basic_attack"}, dawn.tags)
        self.assertIn("buff.basic_attack", dict(dawn.abilities)["sponsor"])
        self.assertEqual([p.id for p in find_content("rune", ["effect.action_delay"])],
                         ["dark_matter"])
        self.assertIn("effect.action_delay", Rune("Dark Matter", "hp", ("attack", "speed")).content_tags)
        with self.assertRaises(ValueError):
            find_content("character", ["role.typo"])

    def test_team_suggestions_respect_requirements_and_synergies(self):
        teams = suggest_teams(["role.support", "dps.basic_attack"], size=3)
        self.assertTrue(teams)
        self.assertEqual(len({r["team"] for r in teams}), len(teams))
        self.assertTrue(any(("dawn", "soul", "buff.basic_attack", "dps.basic_attack")
                            in r["links"] for r in teams))
        self.assertEqual([r["score"] for r in teams],
                         sorted((r["score"] for r in teams), reverse=True))
        with self.assertRaises(ValueError):
            suggest_teams(["role.unknown"])
