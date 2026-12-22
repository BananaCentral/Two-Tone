"""Numeric balance settings. Keep this module limited to literal dictionaries.

Changes to a row invalidate cached battles using that character or Rune.
Shared combat rules and code changes still invalidate the wider cache.
"""

CHARACTER_STATS = {
    "soul": (100, 20, 4, 4, 20, 10),
    "dawn": (100, 30, 2, 6, 30, 0),
    "dylan": (50, 35, 2, 2, 35, 10),
    "luna": (75, 20, 3, 3, 35, 10),
    "logan": (150, 10, 5, 5, 30, 0),
    "lily": (100, 15, 3, 5, 25, 10),
    "tsunade": (150, 25, 5, 3, 5, 10),
    "angel": (125, 20, 3, 3, 25, 10),
    "aurora": (100, 20, 5, 5, 30, 0),
    "shade": (125, 20, 3, 3, 25, 10),
}

RUNE_TUNING = {
    "amplify": {"cooldown": 1, "basic_amplification": 20, "max_stacks": 3},
    "recycle": {"cooldown": 2, "skill_points": 2},
    "aftermath": {"cooldown": 1, "echo": 50},
    "unity": {"cooldown": 2, "advance": 25},
    "dark_matter": {"cooldown": 0, "delay": 80, "delay_single": 100, "delay_group": 60, "immunity_turns": 2},
    "eternal_sun": {"cooldown": 1, "energy": 20},
    "thorns": {"cooldown": 2, "shield": 10, "reflect": 25},
    "sharpness": {"cooldown": 0, "critical_chance": 50, "critical_damage": 50},
    "armored_assault": {"cooldown": 0, "defense_multiplier_halves": 4,
                        "two_piece_defense_multiplier_halves": 3,
                        "attack_budget_per_point": 5, "budget_per_damage_point": 25},
}

CHARACTER_TUNING = {
    "soul": {"basic_quarters": 3, "follow_up_quarters": 1, "ultimate_quarters": 5},
    "dawn": {"basic_quarters": 4, "basic_energy": 20, "trust_fund_sp": 2,
             "sponsor": 100, "sponsor_energy": 20, "ultimate_cost": 80,
             "investment_energy": 20, "investment_sp": 3},
    "dylan": {"basic_quarters": 2, "critical_boost": 5, "critical_turns": 2,
              "critical_max_stacks": 4, "first_strike_marked_quarters": 4,
              "first_strike_unmarked_quarters": 8, "ultimate_quarters": 5,
              "execute_threshold": 10, "critical_execute_threshold": 15},
    "luna": {"basic_quarters": 3, "skill_quarters": 4, "exposed_vulnerability": 20,
             "meteor_quarters": 2},
    "logan": {"basic_quarters": 2, "ultimate_quarters": 5, "siphon": 15,
              "empowered_siphon": 20, "siphon_turns": 2,
              "taunt": 25, "taunt_turns": 3},
    "lily": {"basic_quarters": 2, "skill_quarters": 3, "ultimate_quarters": 5,
             "magical_penetration": 25, "shred": 25, "ultimate_cost": 90},
    "tsunade": {"basic_quarters": 3, "skill_quarters": 4, "ultimate_quarters": 5,
               "stun_chance": 40, "shred_chance": 40, "shred": 25,
               "boost_chance": 40, "attack_boost": 20},
    "aurora": {"basic_quarters": 2, "veil_stacks": 3, "glow_percent": 1,
               "glow_max": 10, "glow_turns": 2, "field_attack": 25,
               "field_turns": 3, "advance": 25, "ultimate_cost": 110},
    "angel": {"basic_quarters": 3, "hydration": 5, "empowered_hydration": 10,
              "hydration_turns": 2, "slow": 25, "slow_turns": 2,
              "tidal_aoe_quarters": 2, "tidal_blast_quarters": 5,
              "tidal_single_quarters": 8, "drain": 25, "ultimate_cost": 100},
    "shade": {"basic_quarters": 1, "proc_boost": 25, "delay_chance": 20,
              "delay": 25, "heal": 10, "party_energy": 5, "skill_energy": 10,
              "desolated_prison_turns": 2, "ultimate_cost": 120},
}

