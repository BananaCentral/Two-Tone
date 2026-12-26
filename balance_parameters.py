"""Numeric balance settings. Keep this module limited to literal dictionaries.

Changes to a row invalidate cached battles using that character or Rune.
Shared combat rules and code changes still invalidate the wider cache.
"""

CHARACTER_STATS = {
    "soul": (80, 20, 5, 5, 20, 10),
    "dawn": (64, 32, 3, 7, 32, 0),
    "dylan": (48, 32, 2, 2, 32, 14),
    "luna": (112, 20, 3, 3, 28, 10),
    "logan": (128, 12, 8, 8, 12, 0),
    "lily": (80, 16, 3, 5, 32, 10),
    "tsunade": (112, 28, 7, 3, 4, 10),
    "angel": (96, 24, 3, 3, 28, 10),
    "aurora": (128, 0, 5, 5, 48, 0),
    "shade": (112, 20, 3, 3, 28, 10),
    "zero": (80, 20, 3, 3, 32, 12),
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
}

CHARACTER_TUNING = {
    "soul": {"basic_quarters": 3, "follow_up_quarters": 1, "ultimate_quarters": 5},
    "dawn": {"basic_quarters": 4, "basic_energy": 20, "trust_fund_sp": 2,
             "sponsor": 100, "sponsor_energy": 20, "ultimate_cost": 80,
             "investment_energy": 20, "investment_sp": 3},
    "dylan": {"basic_quarters": 2, "critical_boost": 15, "critical_turns": 2,
              "critical_max_stacks": 4, "first_strike_marked_quarters": 4,
              "first_strike_unmarked_quarters": 8, "ultimate_quarters": 5,
              "execute_threshold": 10, "critical_execute_threshold": 15},
    "luna": {"basic_quarters": 3, "skill_quarters": 4, "ricochet_percent": 15, "exposed_vulnerability": 20,
             "meteor_quarters": 2},
    "logan": {"basic_quarters": 2, "ultimate_quarters": 5, "siphon": 15,
              "empowered_siphon": 20, "siphon_turns": 2,
              "taunt": 25, "taunt_turns": 3},
    "lily": {"basic_quarters": 2, "skill_quarters": 3, "ultimate_quarters": 5,
             "magical_penetration": 25, "shred": 25, "ultimate_cost": 90},
    "tsunade": {"basic_quarters": 3, "skill_quarters": 4, "ultimate_quarters": 5,
               "stun_chance": 40, "shred_chance": 40, "shred": 25,
               "boost_chance": 40, "attack_boost": 20},
    "aurora": {"basic_hp_percent": 1, "basic_magical_shred": 20, "shred_turns": 2, "skill_hp_percent": 2, "ultimate_hp_percent": 5, "basic_energy": 10,
               "veil_stacks": 3, "glow_percent": 1,
               "glow_max": 10, "glow_turns": 2, "field_attack": 25,
               "field_turns": 3, "advance": 25, "self_advance": 50, "ultimate_cost": 100},
    "angel": {"basic_quarters": 3, "hydration": 5, "empowered_hydration": 10,
              "hydration_turns": 2, "slow": 25, "slow_turns": 2,
              "tidal_aoe_quarters": 2, "tidal_blast_quarters": 5,
              "tidal_single_quarters": 8, "drain": 25, "ultimate_cost": 100},
    "zero": {"basic_quarters": 1, "ultimate_quarters": 5, "ultimate_cost": 80,
             "dot_cap_bonus": 50, "corrosion_basic": 1,
             "screening_speed": 25, "starting_energy_percent": 80, "mesh_critical_chance": 50, "mesh_turns": 2, "mesh_energy": 20,
             "screening_dot_multiplier": 2, "screening_turns": 2},
    "shade": {"basic_quarters": 1, "proc_boost": 50, "delay_chance": 20,
              "delay": 25, "heal": 10, "party_energy": 5, "skill_energy": 10,
              "desolated_prison_turns": 2, "ultimate_cost": 120},
}

