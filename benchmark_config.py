"""Shared deterministic benchmark settings."""
TEST_PROFILES = {
    "basic_focused": {"basic": 75, "skill": 25, "ultimate": 25},
    "skill_focused": {"basic": 25, "skill": 75, "ultimate": 75},
    "balanced": {"basic": 50, "skill": 50, "ultimate": 50},
}
DEFAULT_SEEDS = tuple(range(10))

PROBE_TEAMS = (
    ("soul", "dawn", "dylan", "luna"),
    ("logan", "lily", "tsunade", "angel"),
    ("aurora", "shade", "soul", "luna"),
)
