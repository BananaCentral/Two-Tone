"""Fixed teams for native adapter verification and profiling."""
PROBE_TEAMS = (
    ("soul", "dawn", "dylan", "luna"),
    ("logan", "lily", "tsunade", "angel"),
    ("aurora", "shade", "soul", "luna"),
)

PHASE1_LINEUPS = {
    "monkeys": ("monkey",) * 5,
    "goblins": ("goblin",) * 5,
    "slimes": ("slime",) * 5,
    "tiger_unicorn_monkey_goblin": ("tiger", "unicorn", "monkey", "goblin"),
    "tiger_unicorn_goblin_slime": ("tiger", "unicorn", "goblin", "slime"),
    "tiger_unicorn_slime_monkey": ("tiger", "unicorn", "slime", "monkey"),
    "bear_tiger_monkey_goblin": ("bear", "tiger", "monkey", "goblin"),
    "bear_unicorn_goblin_slime": ("bear", "unicorn", "goblin", "slime"),
    "bear_tiger_slime_monkey": ("bear", "tiger", "slime", "monkey"),
}
