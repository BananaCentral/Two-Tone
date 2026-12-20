# cython: language_level=3
"""Bounded C arithmetic for combat. Unsupported values use the Python path."""

cdef inline long long _round_ratio(long long n, long long d) noexcept:
    cdef unsigned long long magnitude = -n if n < 0 else n
    cdef unsigned long long divisor = d
    cdef unsigned long long q = magnitude // divisor
    cdef unsigned long long r = magnitude % divisor
    if r >= divisor - r:
        q += 1
    return -<long long>q if n < 0 else <long long>q


def round_ratio_fast(numerator, denominator):
    """Return NotImplemented outside the safe C integer range."""
    cdef long long n, d
    if type(numerator) is not int or type(denominator) is not int:
        return NotImplemented
    if not (-9223372036854775807 <= numerator <= 9223372036854775807
            and 0 < denominator <= 9223372036854775807):
        return NotImplemented
    n = numerator
    d = denominator
    return _round_ratio(n, d)


def adjust_damage_fast(damage, vulnerability, fortified):
    """Apply the two combat rounding steps with bounded C integers."""
    cdef long long a, v, f, after, final
    if type(damage) is not int or type(vulnerability) is not int or type(fortified) is not int:
        return NotImplemented
    if not (-100000000 <= damage <= 100000000 and -10000 <= vulnerability <= 10000
            and -10000 <= fortified <= 10000):
        return NotImplemented
    a = damage
    v = vulnerability
    f = fortified
    after = _round_ratio(a * (100 + v), 100)
    final = _round_ratio(after * (100 - f), 100)
    return after, final


def run_battle_loop(battle, profile, max_turns, dawn_target_policy):
    """Execute the complete rating turn loop with a C-typed turn counter."""
    cdef Py_ssize_t completed = 0
    cdef Py_ssize_t limit
    cdef bint changed
    from rating_runner import (
        _run_battle_loop, check_all_ultimates, ready_after_ultimate_checks,
        _perform_ally_turn, run_enemy_turn,
    )
    if battle.minimal_events and battle.compact_events:
        from _twotone_cy_state import run_compact_battle_loop
        result = run_compact_battle_loop(battle, profile, max_turns, dawn_target_policy)
        if result is not NotImplemented:
            return result
    # Preserve Python's arbitrary-size limits and comparison behavior.
    if type(max_turns) is not int or max_turns < 0 or max_turns > 2147483647:
        return _run_battle_loop(battle, profile, max_turns, dawn_target_policy)
    limit = max_turns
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
