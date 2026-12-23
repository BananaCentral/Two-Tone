import unittest

from content_tags import (CATALOG, CHARACTERS, ENEMIES, RUNES, find_content,
                          get_profile, suggest_teams)
from combat_data import phase1_enemies
from rating_report import CHARACTER_FACTORIES
from runes import Rune
from combat_data import enemy_spec, Stats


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
        self.assertIn("effect.action_delay", Rune("Dark Matter", ("hp", "attack", "speed", "critical_chance")).content_tags)
        with self.assertRaises(ValueError):
            find_content("character", ["role.typo"])

    def test_team_suggestions_respect_requirements_and_synergies(self):
        teams = suggest_teams(["role.support", "dps.basic_attack"], size=3)
        self.assertTrue(teams)
        self.assertEqual(len({r["team"] for r in teams}), len(teams))
        self.assertTrue(any(("dawn", "soul", "buff.basic_attack", "action.basic_attack")
                            in r["links"] for r in teams))
        self.assertEqual([r["score"] for r in teams],
                         sorted((r["score"] for r in teams), reverse=True))
        with self.assertRaises(ValueError):
            suggest_teams(["role.unknown"])

    def test_team_ranking_counts_all_links_equally(self):
        from content_tags import formation_rank, synergy_links
        links = synergy_links(("dawn", "soul", "logan", "luna"))
        self.assertIn(("dawn", "soul", "buff.basic_attack", "action.basic_attack"), links)
        self.assertFalse(any(source == target for source, target, *_ in links))
        more = {"team": ("a", "b", "c", "d"), "score": 3,
                "links": [("b", "c", "x", "y"), ("c", "d", "x", "y"),
                          ("d", "b", "x", "y")]}
        fewer = {"team": ("a", "b", "c", "e"), "score": 2,
                 "links": [("a", "b", "x", "y"), ("a", "c", "x", "y")]}
        self.assertLess(formation_rank(more), formation_rank(fewer))

    def test_validation_rejects_bad_rules_and_unscoped_providers(self):
        from dataclasses import replace
        from content_tags import SYNERGIES, validate_profiles, validate_rules
        self.assertTrue(validate_profiles())
        with self.assertRaises(ValueError):
            validate_rules((SYNERGIES[0], SYNERGIES[0]))
        bad = replace(CHARACTERS["dawn"],
                      classification=CHARACTERS["dawn"].classification | {"support.sp"})
        with self.assertRaises(ValueError):
            validate_profiles({"character": {"dawn": bad}})
        bad = replace(CHARACTERS["dawn"], abilities=(("self", frozenset({"support.sp"})),))
        with self.assertRaises(ValueError):
            validate_profiles({"character": {"dawn": bad}})

    def test_rune_activation_metadata(self):
        from content_tags import RUNE_ACTIVATION, active_rune_sets
        from balance_parameters import RUNE_TUNING
        for key, tuning in RUNE_TUNING.items():
            cooldown = tuning["cooldown"]
            self.assertEqual(RUNE_ACTIVATION[key].cooldown_turns, cooldown)
        self.assertEqual(active_rune_sets(["amplify"] * 4), {"amplify": 100})
        self.assertEqual(active_rune_sets(["unity", "unity", "dark_matter", "dark_matter"]),
                         {"unity": 50, "dark_matter": 50})
        self.assertEqual(active_rune_sets(["unity"]), {})
        with self.assertRaises(ValueError):
            active_rune_sets(["unknown"])

    def test_siphon_and_rune_enemy_coverage(self):
        from content_tags import encounter_coverage, rune_compatibility, synergy_links
        self.assertIn(("logan", "dawn", "support.siphon", "effect.damage"),
                      synergy_links(("logan", "dawn", "dylan", "luna")))
        self.assertEqual(rune_compatibility("soul", ["aftermath"] * 4), {})
        self.assertEqual(rune_compatibility("dylan", ["aftermath"] * 4), {"aftermath": 100})
        self.assertEqual(rune_compatibility("logan", ["unity"] * 4), {"unity": 100})
        self.assertEqual(rune_compatibility("soul", ["unity"] * 4), {})
        rows = encounter_coverage(("dawn", "dylan", "logan", "luna"),
                                  ("monkey", "tiger", "unicorn", "bear", "goblin", "slime"),
                                  {"dawn": ["dark_matter"] * 4})
        self.assertTrue(any(r["threat"] == "effect.stun" and not r["responses"] for r in rows))
        self.assertTrue(any(r["enemy"] == "tiger" and "dawn:dark_matter" in r["responses"]
                            for r in rows))

    def test_updated_enemy_and_rune_tags(self):
        from content_tags import rune_enemy_synergies, rune_compatibility
        from rune_synergy import enemy_stat_affinities
        self.assertLessEqual({"effect.bleed", "effect.recoil", "effect.defense_ignore",
                              "action.special_attack", "action.ultimate", "scaling.target_max_hp"},
                             ENEMIES["bear"].tags)
        self.assertIn("mechanic.chance_proc", ENEMIES["goblin"].tags)
        self.assertIn("mechanic.can_crit", ENEMIES["tiger"].tags)
        self.assertNotIn("mechanic.can_crit", ENEMIES["unicorn"].tags)
        self.assertIn("effect.vulnerability", dict(rune_enemy_synergies("thorns", "slime")))
        self.assertIn("effect.speed_boost", dict(rune_enemy_synergies("dark_matter", "tiger")))
        self.assertFalse(rune_enemy_synergies("sharpness", "bear"))
        self.assertEqual(enemy_stat_affinities("bear")["hp"], ("ultimate",))
        self.assertEqual(enemy_stat_affinities("tiger")["speed"], ("swift",))
        self.assertEqual(enemy_stat_affinities("unicorn")["critical_chance"], ())
        with self.assertRaises(ValueError):
            rune_compatibility("tiger", ["thorns"] * 4)

    def test_attack_triggers_and_shred_match_eligible_allies(self):
        from content_tags import synergy_links
        links = synergy_links(("soul", "luna", "lily", "tsunade", "dylan"))
        self.assertIn(("dylan", "soul", "effect.damage", "trigger.ally_attack"), links)
        self.assertIn(("lily", "luna", "effect.damage", "trigger.ally_attack"), links)
        self.assertIn(("lily", "luna", "support.magical_shred", "damage.mixed"), links)
        self.assertIn(("tsunade", "dylan", "support.physical_shred", "damage.physical"), links)
        self.assertNotIn(("lily", "soul", "support.magical_shred", "damage.true"), links)
        self.assertFalse(any(source == target for source, target, *_ in links))
