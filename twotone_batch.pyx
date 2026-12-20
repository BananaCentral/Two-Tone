# cython: language_level=3
"""Compiled batch entry point. Each seed owns its complete battle state."""

def battle_values(allies, enemies, profile, seeds):
    from rating_runner import run_weighted_battle

    values = []
    for seed in seeds:
        result = run_weighted_battle(allies, enemies, profile, seed=seed,
                                     outcome_only=True)
        outcome = result["outcome"]
        if outcome not in ("ally_victory", "enemy_victory"):
            raise RuntimeError("Incomplete shortlist battle")
        values.append(outcome == "ally_victory")
    return values
