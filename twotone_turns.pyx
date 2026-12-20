# cython: language_level=3
"""Typed turn driver and exact timeline arithmetic for compact battles.

Character, enemy and rune effects are dispatched to the shared rules engine.
"""
from fractions import Fraction


def advance_timeline(cycle_value, state):
    """Return NotImplemented for values outside the safe integer bounds."""
    cdef long long cycle, speed, numerator, denominator
    cdef long long best_num = 0, best_den = 1, candidate_num, candidate_den
    cdef long long num, den, scale
    cdef Py_ssize_t i
    if not isinstance(cycle_value, int) or not 0 < cycle_value <= 10000:
        return NotImplemented
    if not state or len(state) > 64:
        return NotImplemented
    cycle = cycle_value
    # Validate Python integers before converting them to bounded C integers.
    for i in range(len(state)):
        py_speed, progress = state[i]
        if (not isinstance(py_speed, int) or not 0 < py_speed <= 10000
                or not 0 <= progress.numerator <= progress.denominator <= 10000):
            return NotImplemented
        speed = py_speed
        numerator = progress.numerator
        denominator = progress.denominator
        if denominator <= 0:
            return NotImplemented
        candidate_num = denominator - numerator
        candidate_den = denominator * speed
        if i == 0 or candidate_num * best_den < best_num * candidate_den:
            best_num = candidate_num
            best_den = candidate_den
    elapsed = Fraction(best_num * cycle, best_den)
    if not elapsed:
        return elapsed, tuple(progress for _, progress in state)
    num = elapsed.numerator
    den = elapsed.denominator
    scale = cycle * den
    result = []
    for i in range(len(state)):
        py_speed, progress = state[i]
        speed = py_speed
        numerator = progress.numerator
        denominator = progress.denominator
        result.append(Fraction(numerator * scale + speed * num * denominator,
                               denominator * scale))
    return elapsed, tuple(result)


def run_turns(battle, profile, dawn_target_policy, max_turns):
    """Drive compact battles with a C counter and shared rule callbacks."""
    from rating_runner import (check_all_ultimates, ready_after_ultimate_checks,
                               run_enemy_turn, _perform_ally_turn)
    cdef long long completed = 0
    cdef long long limit = max_turns
    while battle.outcome is None and completed < limit:
        ready = battle.ready_turns()
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        changed = check_all_ultimates(battle, profile, dawn_target_policy)
        if battle.outcome is not None:
            break
        if changed:
            ready = ready_after_ultimate_checks(battle)
        if not ready:
            continue
        if len(ready) == 1:
            actor_id = ready[0]
        else:
            actor_id = battle.tie_rng.choice(ready)
            battle._emit("turn.actor_selected", "system.turn_tiebreak",
                         actor_id, actor_id,
                         ["domain.turn_order", "domain.random"],
                         amount={"ready_units": ready, "selection": "seeded_random"})
        if battle.units[actor_id].spec.side == "enemy":
            run_enemy_turn(battle, actor_id)
        else:
            _perform_ally_turn(battle, actor_id, profile)
        completed += 1
    return completed
