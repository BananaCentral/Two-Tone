# cython: language_level=3, boundscheck=False, wraparound=False, cdivision=True
# distutils: language=c++
"""Independent native combat storage and numerical kernel.

Python objects enter and leave at the API boundary. The kernel functions below
operate on C structs and C++ vectors without the GIL.
"""
from libc.stdint cimport int64_t, uint32_t
from libcpp.vector cimport vector
from cython.operator cimport dereference as deref

cdef enum Damage:
    PHYSICAL = 0
    MAGICAL = 1
    MIXED = 2
    TRUE = 3
    MIXED_TRUE = 4

cdef struct Ratio:
    int64_t n
    int64_t d

cdef struct Unit:
    int64_t hp
    int64_t attack
    int64_t target_attack
    int64_t armor_n
    int64_t armor_d
    int64_t armor_offset
    int64_t physical
    int64_t magical
    int64_t speed
    int64_t base_speed
    int64_t speed_boost
    int64_t vulnerability
    int64_t fortified
    int64_t critical_quarters
    int64_t critical_n
    int64_t critical_d
    int field_percent
    int shadow_bonus
    Ratio progress
    bint ally
    bint removed

cdef struct RandomState:
    uint32_t words[624]
    int pos

cdef struct Hit:
    int64_t damage
    int64_t absorbed
    int64_t applied
    bint critical
    bint knocked_out

cdef inline int64_t gcd(int64_t a, int64_t b) noexcept nogil:
    cdef int64_t r
    if a < 0:
        a = -a
    while b:
        r = a % b
        a = b
        b = r
    return a

cdef inline Ratio reduced(int64_t n, int64_t d) noexcept nogil:
    cdef int64_t g = gcd(n, d)
    cdef Ratio result
    result.n = n // g
    result.d = d // g
    return result

cdef inline int64_t rounded(int64_t n, int64_t d) noexcept nogil:
    cdef int64_t q, r
    if n < 0:
        return -rounded(-n, d)
    q = n // d
    r = n % d
    return q + (r >= d - r)

cdef inline bint alive(Unit* u) noexcept nogil:
    return u.hp > 0 and not u.removed

cdef uint32_t random_word(RandomState* rng) noexcept nogil:
    cdef uint32_t y
    cdef int i
    if rng.pos >= 624:
        for i in range(624):
            y = (rng.words[i] & <uint32_t>0x80000000) | (rng.words[(i + 1) % 624] & <uint32_t>0x7fffffff)
            rng.words[i] = rng.words[(i + 397) % 624] ^ (y >> 1) ^ (<uint32_t>0x9908b0df if y & 1 else 0)
        rng.pos = 0
    y = rng.words[rng.pos]
    rng.pos += 1
    y ^= y >> 11
    y ^= (y << 7) & <uint32_t>0x9d2c5680
    y ^= (y << 15) & <uint32_t>0xefc60000
    return y ^ (y >> 18)

cdef int random_below(RandomState* rng, int bound) noexcept nogil:
    cdef int bits = 0, n = bound
    cdef uint32_t value
    while n:
        bits += 1
        n >>= 1
    while True:
        value = random_word(rng) >> (32 - bits)
        if value < bound:
            return value

# Inputs are bounded at the Python boundary. Products fit signed 64-bit.
cdef Hit resolve_hit(Unit* attacker, Unit* target, int64_t raw, int kind,
                     int64_t ignore, RandomState* rng, vector[int64_t]* shields) noexcept nogil:
    cdef int64_t defense_twice = 0, numerator, denominator, damage, n, absorbed = 0, take, chance
    cdef size_t i = 0
    cdef int64_t* pool
    cdef Hit hit
    hit.critical = False
    hit.knocked_out = False
    hit.damage = -1
    if kind == TRUE or attacker.attack == 0:
        damage = raw
    else:
        if kind == PHYSICAL:
            defense_twice = 2 * target.physical
        elif kind == MAGICAL:
            defense_twice = 2 * target.magical
        else:
            defense_twice = target.physical + target.magical
        denominator = attacker.attack * 200
        numerator = denominator - defense_twice * (100 - ignore)
        if numerator < 0:
            numerator = 0
        if kind == MIXED_TRUE:
            numerator += denominator
            denominator *= 2
        damage = rounded(raw * numerator, denominator)
    n = 100 + target.vulnerability
    if n < 0 or (n and damage > <int64_t>4000000000000000000 // n):
        return hit
    damage = rounded(damage * n, 100)
    n = 100 - (50 if target.fortified > 50 else target.fortified)
    if damage > <int64_t>4000000000000000000 // n:
        return hit
    damage = rounded(damage * n, 100)
    if damage > <int64_t>4000000000000000000 // attacker.critical_n:
        return hit
    if damage > 0:
        chance = attacker.critical_quarters
        if attacker.ally and attacker.shadow_bonus:
            chance = rounded(chance * (100 + attacker.shadow_bonus), 100)
        if chance >= 400:
            hit.critical = True
        elif chance > 0:
            hit.critical = random_below(rng, 400) + 1 <= chance
        if hit.critical:
            damage = rounded(damage * attacker.critical_n, attacker.critical_d)
    hit.damage = damage
    while i < shields.size() and damage > 0:
        pool = shields.data()
        take = pool[0] if pool[0] < damage else damage
        pool[0] -= take
        damage -= take
        absorbed += take
        if pool[0] == 0:
            shields.erase(shields.begin())
        else:
            break
    hit.absorbed = absorbed
    hit.applied = target.hp if target.hp < damage else damage
    target.hp -= hit.applied
    hit.knocked_out = target.hp == 0
    if hit.knocked_out:
        target.removed = not target.ally
    return hit

# Progress ratios are bounded before committing a step. The caller can use
# the arbitrary-precision reference when a custom configuration exceeds it.
cdef bint advance(vector[Unit]* units, int64_t cycle, Ratio* elapsed,
                  vector[Ratio]* scratch) noexcept nogil:
    cdef size_t i
    cdef Unit* u
    cdef int64_t n, d, best_n = 0, best_d = 1, out_n, out_d
    cdef Ratio value, dt, time
    cdef bint first = True
    scratch.clear()
    for i in range(units.size()):
        u = &deref(units)[i]
        if not alive(u):
            continue
        if u.progress.n >= u.progress.d:
            return True
        if u.speed <= 0 or u.speed > 1000 or u.progress.d > 1048576 or u.progress.n < -1048576:
            return False
        n = u.progress.d - u.progress.n
        d = u.progress.d * u.speed
        if first or n * best_d < best_n * d:
            best_n, best_d = n, d
            first = False
    if first:
        return False
    dt = reduced(best_n * cycle, best_d)
    # Limit cross-products before adding the elapsed clock.
    if elapsed.d > 1048576 or elapsed.n > 1000000000 or dt.d > 1048576 or dt.n > 1000000000:
        return False
    time = reduced(elapsed.n * dt.d + dt.n * elapsed.d, elapsed.d * dt.d)
    if time.d > 1048576 or time.n > 1000000000:
        return False
    for i in range(units.size()):
        u = &deref(units)[i]
        if not alive(u):
            scratch.push_back(u.progress)
            continue
        out_n = u.progress.n * best_d + u.speed * best_n * u.progress.d
        out_d = u.progress.d * best_d
        value = reduced(out_n, out_d)
        if value.n > 1048576 or value.n < -1048576 or value.d > 1048576:
            return False
        scratch.push_back(value)
    for i in range(units.size()):
        deref(units)[i].progress = deref(scratch)[i]
    elapsed[0] = time
    return True

cdef class NativeCombatCore:
    """C-owned combat state. Inputs use integer stats and quarter-point crit chance."""
    cdef vector[Unit] _units
    cdef vector[vector[int64_t]] _shields
    cdef vector[Ratio] _scratch
    cdef RandomState _critical_rng
    cdef Ratio _elapsed
    cdef int64_t _cycle

    def __init__(self, units, int cycle, int seed):
        import random
        cdef Unit unit
        cdef object row, state
        cdef vector[int64_t] shields
        cdef int i
        if cycle < 1 or cycle > 1000000:
            raise ValueError("cycle outside native range")
        self._cycle = cycle
        self._elapsed.n = 0
        self._elapsed.d = 1
        state = random.Random(seed).getstate()[1]
        for i in range(624):
            self._critical_rng.words[i] = state[i]
        self._critical_rng.pos = state[624]
        for row in units:
            unit.hp = row["hp"]
            unit.attack = row["attack"]
            unit.physical = row["physical"]
            unit.magical = row["magical"]
            unit.speed = row["speed"]
            unit.base_speed = unit.speed
            unit.speed_boost = 0
            unit.vulnerability = row.get("vulnerability", 0)
            unit.fortified = row.get("fortified", 0)
            unit.critical_quarters = row.get("critical_quarters", 0)
            unit.critical_n = row.get("critical_n", 3)
            unit.critical_d = row.get("critical_d", 2)
            unit.field_percent = 0
            unit.shadow_bonus = 0
            if (not 0 <= unit.hp <= 1000000 or not 0 <= unit.attack <= 1000000
                    or not -1000000 <= unit.physical <= 1000000
                    or not -1000000 <= unit.magical <= 1000000
                    or not 1 <= unit.speed <= 1000 or not -10000 <= unit.vulnerability <= 10000
                    or not -10000 <= unit.fortified <= 10000
                    or not 0 <= unit.critical_quarters <= 400
                    or not 1 <= unit.critical_n <= 10000 or not 1 <= unit.critical_d <= 10000):
                raise ValueError("unit outside native range")
            unit.progress.n = 0
            unit.progress.d = 1
            unit.ally = bool(row["ally"])
            unit.removed = unit.hp == 0
            self._units.push_back(unit)
            shields.clear()
            for value in row.get("shields", ()):
                if not 0 < value <= 1000000:
                    raise ValueError("shield outside native range")
                shields.push_back(value)
            self._shields.push_back(shields)
        if self._units.empty():
            raise ValueError("at least one unit is required")

    def advance(self):
        cdef bint ok
        cdef size_t i
        cdef list ready = []
        with nogil:
            ok = advance(&self._units, self._cycle, &self._elapsed, &self._scratch)
        if not ok:
            raise OverflowError("native timeline range exceeded or no living units")
        for i in range(self._units.size()):
            if alive(&self._units[i]) and self._units[i].progress.n >= self._units[i].progress.d:
                ready.append(i)
        return ready

    def spend_turn(self, size_t index):
        cdef Ratio p
        if index >= self._units.size():
            raise IndexError(index)
        p = self._units[index].progress
        if p.n < p.d:
            raise ValueError("unit is not ready")
        self._units[index].progress = reduced(p.n - p.d, p.d)

    def hit(self, size_t attacker, size_t target, int64_t raw, int kind,
            int64_t ignore=0):
        cdef Hit result
        if attacker >= self._units.size() or target >= self._units.size():
            raise IndexError("unit index")
        if not 0 <= raw <= 1000000 or not 0 <= kind <= 4 or not -10000 <= ignore <= 10000:
            raise ValueError("hit outside native range")
        if not alive(&self._units[target]):
            raise ValueError("target is not alive")
        with nogil:
            result = resolve_hit(&self._units[attacker], &self._units[target], raw, kind,
                                 ignore, &self._critical_rng, &self._shields[target])
        if result.damage < 0:
            raise OverflowError("native damage range exceeded")
        return result.damage, result.absorbed, result.applied, bool(result.critical), bool(result.knocked_out)

    def snapshot(self):
        cdef size_t i, j
        cdef list rows = []
        for i in range(self._units.size()):
            rows.append({"hp": self._units[i].hp,
                         "progress": (self._units[i].progress.n, self._units[i].progress.d),
                         "shields": [self._shields[i][j] for j in range(self._shields[i].size())]})
        return rows, (self._elapsed.n, self._elapsed.d)


cdef struct TimedPercent:
    int64_t percent
    int turns


cdef void tick_percent(vector[TimedPercent]* effects) noexcept nogil:
    cdef size_t i = 0
    while i < effects.size():
        effects[0][i].turns -= 1
        if effects[0][i].turns <= 0:
            effects.erase(effects.begin() + i)
        else:
            i += 1


cdef int64_t sum_percent(vector[TimedPercent]* effects) noexcept nogil:
    cdef size_t i
    cdef int64_t result = 0
    for i in range(effects.size()):
        result += effects[0][i].percent
    return result


cdef void add_percent(vector[TimedPercent]* effects, int64_t percent, int turns) noexcept nogil:
    cdef TimedPercent effect
    effect.percent = percent
    effect.turns = turns
    effects.push_back(effect)


cdef bint lily_attack(vector[Unit]* units, vector[vector[TimedPercent]]* shred,
                      vector[vector[TimedPercent]]* vuln, vector[int]* amp_turns,
                      vector[uint32_t]* pending, vector[int64_t]* basic_amp, bint is_basic, vector[int64_t]* energy,
                      vector[int64_t]* base_magic, size_t actor, int quarters,
                      int penetration, int shred_percent, bint apply_shred,
                      RandomState* crit, int echo=0, int64_t* excluded=NULL, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef size_t i, j, count = 0
    cdef Unit attacker, target
    cdef Hit hit
    cdef vector[int64_t] empty_shields
    cdef int64_t raw, amp, mask, physical_shred, magical_shred, total = 0, pool, share
    attacker = units[0][actor]
    amp = 25 if amp_turns[0][actor] else 0
    for j in range(units.size()):
        if pending[0][actor] & (<uint32_t>1 << j):
            amp += 25
    pending[0][actor] = 0
    if is_basic:
        amp += basic_amp[0][actor]
        basic_amp[0][actor] = 0
    raw = rounded(attacker.attack * quarters, 4)
    raw = rounded(raw * (100 + amp), 100)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        target = units[0][i]
        magical_shred = sum_percent(&shred[0][i])
        target.magical = rounded(base_magic[0][i] * (100 - magical_shred), 100)
        target.magical -= rounded(base_magic[0][i] * penetration, 100)
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, MAGICAL, 0, crit, &empty_shields)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        total += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        if apply_shred and alive(&units[0][i]):
            add_percent(&shred[0][i], shred_percent, 2)
    if echo and total:
        pool = rounded(total * echo, 400)
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                count += 1
        if count:
            j = 0
            attacker.critical_quarters = 0
            for i in range(units.size()):
                if units[0][i].ally or not alive(&units[0][i]):
                    continue
                target = units[0][i]
                target.vulnerability = sum_percent(&vuln[0][i])
                share = pool // count + (1 if j < pool % count else 0)
                hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty_shields)
                if hit.damage < 0:
                    return False
                if excluded != NULL:
                    excluded[0] += hit.applied
                units[0][i].hp = target.hp
                units[0][i].removed = target.removed
                j += 1
    return True


cdef size_t support_target(vector[Unit]* units, size_t actor, RandomState* rng) noexcept nogil:
    cdef vector[size_t] tied
    cdef size_t i
    cdef int64_t best = -1
    for i in range(units.size()):
        if i == actor or not units[0][i].ally or not alive(&units[0][i]):
            continue
        if units[0][i].target_attack > best:
            best = units[0][i].target_attack
            tied.clear()
        if units[0][i].target_attack == best:
            tied.push_back(i)
    if tied.empty():
        return units.size()
    return tied[random_below(rng, tied.size())]


cdef size_t single_enemy(vector[Unit]* units, RandomState* rng) noexcept nogil:
    cdef vector[size_t] tied
    cdef size_t i
    cdef int draw = random_below(rng, 100) + 1
    cdef int64_t best = 0
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if tied.empty() or (draw <= 50 and units[0][i].hp < best) or (50 < draw <= 80 and units[0][i].hp > best):
            tied.clear()
            best = units[0][i].hp
        if draw > 80 or units[0][i].hp == best:
            tied.push_back(i)
    if tied.empty():
        return units.size()
    return tied[random_below(rng, tied.size())]


cdef bint dawn_basic(vector[Unit]* units, vector[vector[TimedPercent]]* shred,
                     vector[vector[TimedPercent]]* vuln, vector[int64_t]* base_magic,
                     vector[int]* amp_turns, vector[uint32_t]* pending,
                     vector[int64_t]* basic_amp, size_t actor, size_t target_id,
                     int quarters, RandomState* crit, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef Unit attacker = units[0][actor], target = units[0][target_id]
    cdef PhysicalShred item
    cdef vector[int64_t] empty
    cdef int64_t amp = basic_amp[0][actor], raw
    cdef size_t j
    cdef Hit hit
    basic_amp[0][actor] = 0
    if amp_turns[0][actor]:
        amp += 25
    for j in range(units.size()):
        if pending[0][actor] & (<uint32_t>1 << j):
            amp += 25
    pending[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    target.magical = rounded(base_magic[0][target_id] * (100 - sum_percent(&shred[0][target_id])), 100)
    target.vulnerability = sum_percent(&vuln[0][target_id])
    hit = resolve_hit(&attacker, &target, raw, MAGICAL, 0, crit, &empty)
    if hit.damage < 0:
        return False
    if damage != NULL:
        damage[0][target_id] = hit.applied
    units[0][target_id].hp = target.hp
    units[0][target_id].removed = target.removed
    return True


cdef struct PhysicalShred:
    int source
    int percent
    int turns


cdef void progress_add(Unit* u, int percent) noexcept nogil:
    cdef Ratio p = u.progress
    u.progress = reduced(p.n * 100 + p.d * percent, p.d * 100)


cdef size_t blast_enemy(vector[Unit]* units, RandomState* rng) noexcept nogil:
    cdef vector[size_t] tied
    cdef size_t i
    cdef int best = -1, score
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        score = 1
        if i and not units[0][i-1].ally and alive(&units[0][i-1]):
            score += 1
        if i+1 < units.size() and not units[0][i+1].ally and alive(&units[0][i+1]):
            score += 1
        if score > best:
            best = score
            tied.clear()
        if score == best:
            tied.push_back(i)
    if tied.empty():
        return units.size()
    return tied[random_below(rng, tied.size())]


cdef bint tsunade_attack(vector[Unit]* units, vector[vector[PhysicalShred]]* physical_shred,
                         vector[vector[TimedPercent]]* attack_boosts, vector[int64_t]* basic_amp,
                         size_t actor, size_t center, int shape, int quarters,
                         int shred_amount, bint apply_shred, RandomState* crit, int echo=0,
                         int64_t* excluded=NULL, vector[int64_t]* damage=NULL,
                         vector[vector[TimedPercent]]* vuln=NULL) noexcept nogil:
    cdef Unit attacker = units[0][actor], target
    cdef PhysicalShred item
    cdef vector[int64_t] empty
    cdef Hit hit
    cdef size_t i, j
    cdef int percent, count
    cdef int64_t raw, amp = 0, total = 0, pool, share
    cdef size_t count_living = 0
    cdef int64_t effective = rounded(attacker.target_attack * (100 + attacker.field_percent + sum_percent(&attack_boosts[0][actor])), 100)
    attacker.attack = rounded(attacker.armor_offset + effective * attacker.armor_n, attacker.armor_d)
    if shape == 0:
        amp = basic_amp[0][actor]
        basic_amp[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center:
            continue
        if shape == 1 and (i + 1 < center or i > center + 1):
            continue
        target = units[0][i]
        percent = 0
        for j in range(physical_shred[0][i].size()):
            percent += physical_shred[0][i][j].percent
        target.physical = rounded(target.physical * (100 - percent), 100)
        if vuln != NULL:
            target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, PHYSICAL, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        total += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        if apply_shred and alive(&units[0][i]):
            count = 0
            for j in range(physical_shred[0][i].size()):
                if physical_shred[0][i][j].source == actor:
                    count += 1
            if count >= 2:
                for j in range(physical_shred[0][i].size()):
                    if physical_shred[0][i][j].source == actor:
                        physical_shred[0][i][j].turns = 2
            else:
                item.source = actor
                item.percent = shred_amount
                item.turns = 2
                physical_shred[0][i].push_back(item)
    if echo and total:
        pool = rounded(total * echo, 400)
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                count_living += 1
        if count_living:
            j = 0
            attacker.critical_quarters = 0
            for i in range(units.size()):
                if units[0][i].ally or not alive(&units[0][i]):
                    continue
                target = units[0][i]
                if vuln != NULL:
                    target.vulnerability = sum_percent(&vuln[0][i])
                share = pool // count_living + (1 if j < pool % count_living else 0)
                hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
                if hit.damage < 0:
                    return False
                if excluded != NULL:
                    excluded[0] += hit.applied
                units[0][i].hp = target.hp
                units[0][i].removed = target.removed
                j += 1
    if alive(&units[0][actor]):
        progress_add(&units[0][actor], 20)
    return True


cdef struct Slow:
    int source
    int percent
    int turns


cdef void update_speed(Unit* u, vector[Slow]* slows) noexcept nogil:
    cdef size_t i
    cdef int percent = 0
    for i in range(slows.size()):
        percent += slows[0][i].percent
    u.speed = rounded(u.base_speed * (100 + u.speed_boost - percent), 100)
    if u.speed < 1:
        u.speed = 1


cdef void slow_target(vector[Unit]* units, vector[vector[Slow]]* slows,
                      size_t target, int source, int percent, int turns) noexcept nogil:
    cdef size_t i
    cdef Slow effect
    for i in range(slows[0][target].size()):
        if slows[0][target][i].source == source:
            slows[0][target][i].percent = percent
            slows[0][target][i].turns = turns
            update_speed(&units[0][target], &slows[0][target])
            return
    effect.source = source
    effect.percent = percent
    effect.turns = turns
    slows[0][target].push_back(effect)
    update_speed(&units[0][target], &slows[0][target])


cdef void end_slow(Unit* u, vector[Slow]* slows) noexcept nogil:
    cdef size_t i = 0
    while i < slows.size():
        slows[0][i].turns -= 1
        if slows[0][i].turns <= 0:
            slows.erase(slows.begin() + i)
        else:
            i += 1
    update_speed(u, slows)


cdef bint angel_attack(vector[Unit]* units, vector[vector[TimedPercent]]* shred,
                       vector[vector[TimedPercent]]* vuln, vector[int64_t]* base_magic,
                       vector[int]* amp_turns, vector[uint32_t]* pending,
                       vector[int64_t]* basic_amp, size_t actor, size_t center,
                       int shape, int quarters, RandomState* crit, int echo=0, bint is_basic=False,
                       int64_t* excluded=NULL, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef Unit attacker = units[0][actor], target
    cdef vector[int64_t] empty
    cdef Hit hit
    cdef size_t i, j, count = 0
    cdef int64_t amp = 0, raw, total = 0, pool, share
    if is_basic:
        amp = basic_amp[0][actor]
        basic_amp[0][actor] = 0
    if amp_turns[0][actor]:
        amp += 25
    for j in range(units.size()):
        if pending[0][actor] & (<uint32_t>1 << j):
            amp += 25
    pending[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center or shape == 1 and (i+1 < center or i > center+1):
            continue
        target = units[0][i]
        target.magical = rounded(base_magic[0][i] * (100 - sum_percent(&shred[0][i])), 100)
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, MAGICAL, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        total += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
    if echo and total:
        pool = rounded(total * echo, 400)
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                count += 1
        if count:
            j = 0
            attacker.critical_quarters = 0
            for i in range(units.size()):
                if units[0][i].ally or not alive(&units[0][i]):
                    continue
                target = units[0][i]
                target.vulnerability = sum_percent(&vuln[0][i])
                share = pool // count + (1 if j < pool % count else 0)
                hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
                if hit.damage < 0:
                    return False
                if excluded != NULL:
                    excluded[0] += hit.applied
                units[0][i].hp = target.hp
                units[0][i].removed = target.removed
                j += 1
    return True


cdef bint soul_follow(vector[Unit]* units, vector[int]* kinds, vector[int]* charges,
                       vector[vector[TimedPercent]]* vuln, size_t source, size_t center,
                       int shape, int quarters, RandomState* crit, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef size_t i, soul = units.size(), count = 0, index = 0
    cdef Unit attacker, target
    cdef vector[int64_t] empty
    cdef int64_t raw, share
    cdef Hit hit
    if kinds[0][source] == 10:
        return True
    for i in range(units.size()):
        if kinds[0][i] == 10 and alive(&units[0][i]):
            soul = i
            break
    if soul == units.size() or not charges[0][soul]:
        return True
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center or shape == 1 and (i+1 < center or i > center+1):
            continue
        count += 1
    if not count:
        return True
    charges[0][soul] -= 1
    attacker = units[0][soul]
    raw = rounded(attacker.attack * quarters, 4)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center or shape == 1 and (i+1 < center or i > center+1):
            continue
        share = raw // count + (1 if index < raw % count else 0)
        target = units[0][i]
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        index += 1
    return True

cdef int64_t enemy_health(vector[Unit]* units) noexcept nogil:
    cdef size_t i
    cdef int64_t total = 0
    for i in range(units.size()):
        if not units[0][i].ally:
            total += units[0][i].hp
    return total

cdef void blood_siphon(vector[Unit]* units, vector[int64_t]* max_hp,
                       vector[int]* blood_expiry, size_t actor, size_t logan,
                       int64_t lost) noexcept nogil:
    if logan == units.size() or not alive(&units[0][actor]) or lost <= 0:
        return
    units[0][actor].hp += rounded(lost * (20 if blood_expiry[0][actor] else 15), 100)
    if units[0][actor].hp > max_hp[0][actor]:
        units[0][actor].hp = max_hp[0][actor]

cdef void set_aurora_field(vector[Unit]* units, int percent) noexcept nogil:
    cdef size_t i
    cdef int64_t effective
    for i in range(units.size()):
        if not units[0][i].ally:
            continue
        units[0][i].field_percent = percent
        effective = rounded(units[0][i].target_attack * (100 + percent), 100)
        units[0][i].attack = rounded(units[0][i].armor_offset + effective * units[0][i].armor_n,
                                     units[0][i].armor_d)

cdef void aurora_trigger(vector[Unit]* units, size_t source, size_t aurora, int field) noexcept nogil:
    if field and aurora != units.size() and source != aurora and alive(&units[0][aurora]):
        progress_add(&units[0][aurora], 25)

cdef void transfer_glow(vector[Unit]* units, vector[int]* stacks, vector[int]* duration,
                        size_t dead, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef size_t offset, i
    cdef int amount
    if not stacks[0][dead] or alive(&units[0][dead]):
        return
    amount = rounded(stacks[0][dead], 2)
    for offset in range(1, units.size()):
        i = (dead + offset) % units.size()
        if units[0][i].ally != units[0][dead].ally:
            continue
        if alive(&units[0][i]) or (damage != NULL and i > dead and damage[0][i] >= 0):
            if stacks[0][i] + amount > 10:
                stacks[0][i] = 10
            else:
                stacks[0][i] += amount
            if duration[0][i] < duration[0][dead]:
                duration[0][i] = duration[0][dead]
            break
    stacks[0][dead] = duration[0][dead] = 0

cdef void transfer_attack_glow(vector[Unit]* units, vector[int]* stacks, vector[int]* duration,
                              vector[int64_t]* damage) noexcept nogil:
    cdef size_t i
    if damage == NULL:
        return
    for i in range(units.size()):
        if damage[0][i] >= 0:
            transfer_glow(units, stacks, duration, i, damage)

cdef void reset_damage(vector[int64_t]* damage) noexcept nogil:
    cdef size_t i
    if damage != NULL:
        for i in range(damage.size()):
            damage[0][i] = -1

cdef bint luna_react(vector[Unit]* units, vector[int]* expiry, vector[int]* turns,
                     vector[vector[TimedPercent]]* vuln, vector[int64_t]* damage,
                     vector[int64_t]* max_hp, vector[int]* blood_expiry,
                     size_t source, size_t luna, size_t logan, RandomState* crit,
                     vector[int]* glow_stacks, vector[int]* glow_duration) noexcept nogil:
    cdef size_t i
    cdef bint triggered = False
    cdef int64_t amount = 0, lost = 0
    cdef Unit attacker, target
    cdef Hit hit
    cdef vector[int64_t] empty
    if luna == units.size() or damage == NULL:
        return True
    if source == luna:
        for i in range(units.size()):
            if damage[0][i] >= 0 and alive(&units[0][i]) and not expiry[0][i]:
                expiry[0][i] = turns[0][i] + 2
        return True
    for i in range(units.size()):
        if damage[0][i] >= 0:
            if expiry[0][i]:
                triggered = True
            amount += rounded(damage[0][i], 10)
    if not triggered or not amount:
        return True
    attacker = units[0][luna]
    attacker.critical_quarters = 0
    for i in range(units.size()):
        if not expiry[0][i] or not alive(&units[0][i]):
            continue
        target = units[0][i]
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, amount, TRUE, 0, crit, &empty)
        if hit.damage < 0:
            return False
        lost += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        transfer_glow(units, glow_stacks, glow_duration, i)
    blood_siphon(units, max_hp, blood_expiry, luna, logan, lost)
    return True

cdef bint deferred_echo_attack(vector[Unit]* units, vector[int64_t]* damage,
                               vector[vector[TimedPercent]]* vuln, vector[int64_t]* max_hp,
                               vector[int]* blood_expiry, size_t source, size_t logan,
                               int echo, RandomState* crit, vector[int]* glow_stacks,
                               vector[int]* glow_duration) noexcept nogil:
    cdef size_t i, count = 0, index = 0
    cdef int64_t total = 0, pool, share, lost = 0
    cdef Unit attacker = units[0][source], target
    cdef Hit hit
    cdef vector[int64_t] empty
    for i in range(units.size()):
        if damage[0][i] >= 0:
            total += damage[0][i]
        if not units[0][i].ally and alive(&units[0][i]):
            count += 1
    if not count or not total:
        return True
    pool = rounded(total * echo, 400)
    attacker.critical_quarters = 0
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        target = units[0][i]
        target.vulnerability = sum_percent(&vuln[0][i])
        share = pool // count + (1 if index < pool % count else 0)
        hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
        if hit.damage < 0:
            return False
        lost += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        transfer_glow(units, glow_stacks, glow_duration, i)
        index += 1
    blood_siphon(units, max_hp, blood_expiry, source, logan, lost)
    return True

cdef bint dylan_attack(vector[Unit]* units, vector[int]* marks, vector[int]* crit_stacks,
                       vector[int64_t]* max_hp,
                       vector[vector[PhysicalShred]]* physical_shred,
                       vector[vector[TimedPercent]]* vuln, vector[int64_t]* basic_amp,
                       size_t actor, size_t center, int shape, int quarters, bint basic,
                       int crit_boost, int execute, int crit_execute, RandomState* crit,
                       int echo=0, int64_t* excluded=NULL, int64_t* executed=NULL, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef Unit attacker = units[0][actor], target
    cdef vector[int64_t] empty
    cdef Hit hit
    cdef size_t i, j
    cdef int defense = 0, amp = 0
    cdef int64_t raw, effective, total = 0, pool, share
    cdef size_t count = 0, index = 0
    effective = rounded(attacker.target_attack * (100 + attacker.field_percent), 100)
    attacker.attack = rounded(attacker.armor_offset + effective * attacker.armor_n, attacker.armor_d)
    attacker.critical_quarters = rounded(attacker.critical_quarters * (100 + crit_boost * crit_stacks[0][actor]), 100)
    if basic:
        amp = basic_amp[0][actor]
        basic_amp[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center or shape == 1 and (i+1 < center or i > center+1):
            continue
        target = units[0][i]
        defense = 0
        for j in range(physical_shred[0][i].size()):
            defense += physical_shred[0][i][j].percent
        target.physical = rounded(target.physical * (100 - defense), 100)
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, PHYSICAL, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        total += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        if alive(&units[0][i]):
            if marks[0][i]:
                if target.hp * 100 <= max_hp[0][i] * (crit_execute if hit.critical else execute):
                    if executed != NULL:
                        executed[0] += target.hp
                    units[0][i].hp = 0
                    units[0][i].removed = True
            else:
                marks[0][i] = 2
    if echo and total:
        pool = rounded(total * echo, 400)
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                count += 1
        if count:
            attacker.critical_quarters = 0
            for i in range(units.size()):
                if units[0][i].ally or not alive(&units[0][i]):
                    continue
                target = units[0][i]
                target.vulnerability = sum_percent(&vuln[0][i])
                share = pool // count + (1 if index < pool % count else 0)
                hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
                if hit.damage < 0:
                    return False
                if excluded != NULL:
                    excluded[0] += hit.applied
                units[0][i].hp = target.hp
                units[0][i].removed = target.removed
                index += 1
    return True


cdef bint soul_attack(vector[Unit]* units, vector[vector[TimedPercent]]* vuln,
                       vector[int64_t]* basic_amp, size_t actor, size_t center,
                       int shape, int quarters, bint basic, RandomState* crit, vector[int64_t]* damage=NULL) noexcept nogil:
    cdef Unit attacker = units[0][actor], target
    cdef vector[int64_t] empty
    cdef Hit hit
    cdef size_t i
    cdef int64_t raw, amp = 0
    if basic:
        amp = basic_amp[0][actor]
        basic_amp[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if shape == 0 and i != center or shape == 1 and (i+1 < center or i > center+1):
            continue
        target = units[0][i]
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, TRUE, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
    return True

cdef bint luna_attack(vector[Unit]* units, vector[vector[PhysicalShred]]* physical_shred,
                      vector[vector[TimedPercent]]* shred, vector[vector[TimedPercent]]* vuln,
                      vector[int64_t]* basic_amp, size_t actor, int quarters, bint basic,
                      RandomState* crit, int echo, int64_t* excluded,
                      vector[int64_t]* damage) noexcept nogil:
    cdef size_t i, j, count = 0, index = 0
    cdef int64_t raw, amp = 0, total = 0, pool, share
    cdef int defense
    cdef Unit attacker = units[0][actor], target
    cdef Hit hit
    cdef vector[int64_t] empty
    if basic:
        amp = basic_amp[0][actor]
        basic_amp[0][actor] = 0
    raw = rounded(rounded(attacker.attack * quarters, 4) * (100 + amp), 100)
    for i in range(units.size()):
        if not units[0][i].ally and alive(&units[0][i]):
            count += 1
    if not count:
        return True
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        target = units[0][i]
        defense = 0
        for j in range(physical_shred[0][i].size()):
            defense += physical_shred[0][i][j].percent
        target.physical = rounded(target.physical * (100 - defense), 100)
        target.magical = rounded(target.magical * (100 - sum_percent(&shred[0][i])), 100)
        target.vulnerability = sum_percent(&vuln[0][i])
        share = raw // count + (1 if index < raw % count else 0)
        hit = resolve_hit(&attacker, &target, share, MIXED, 0, crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        total += hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
        index += 1
    if echo and total:
        pool = rounded(total * echo, 400)
        count = 0
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                count += 1
        index = 0
        attacker.critical_quarters = 0
        if count:
            for i in range(units.size()):
                if units[0][i].ally or not alive(&units[0][i]):
                    continue
                target = units[0][i]
                target.vulnerability = sum_percent(&vuln[0][i])
                share = pool // count + (1 if index < pool % count else 0)
                hit = resolve_hit(&attacker, &target, share, TRUE, 0, crit, &empty)
                if hit.damage < 0:
                    return False
                excluded[0] += hit.applied
                units[0][i].hp = target.hp
                units[0][i].removed = target.removed
                index += 1
    return True

cdef void luna_exposed(vector[Unit]* units, vector[vector[TimedPercent]]* vuln) noexcept nogil:
    cdef size_t i, j
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        if vuln[0][i].size() >= 2:
            for j in range(vuln[0][i].size()):
                vuln[0][i][j].turns = 2
        else:
            add_percent(&vuln[0][i], 20, 2)


cdef struct SkillRunes:
    int amplify
    int amplify_cd
    int amplify_ready
    int amplify_stacks
    int recycle
    int recycle_cd
    int recycle_ready
    int unity
    int unity_cd
    int unity_ready
    int aftermath
    int aftermath_cd
    int aftermath_ready
    int thorns_shield
    int thorns_reflect
    int thorns_cd
    int thorns_ready


cdef void skill_runes(vector[Unit]* units, vector[SkillRunes]* runes,
                      vector[int64_t]* basic_amp, vector[int]* turns,
                      size_t actor, int* sp, int cap, bint sponsor, bint recycle=True) noexcept nogil:
    cdef SkillRunes* r = &runes[0][actor]
    cdef size_t i
    cdef Ratio p
    if recycle and r.recycle and turns[0][actor] >= r.recycle_ready and sp[0] < cap:
        sp[0] += r.recycle
        if sp[0] > cap:
            sp[0] = cap
        r.recycle_ready = turns[0][actor] + r.recycle_cd + 1
    if sponsor and r.unity and turns[0][actor] >= r.unity_ready:
        for i in range(units.size()):
            if units[0][i].ally and alive(&units[0][i]):
                p = units[0][i].progress
                units[0][i].progress = reduced(p.n * 400 + p.d * r.unity, p.d * 400)
        r.unity_ready = turns[0][actor] + r.unity_cd + 1
    if r.amplify and turns[0][actor] >= r.amplify_ready and r.amplify_stacks < 3:
        r.amplify_stacks += 1
        basic_amp[0][actor] += r.amplify


cdef void basic_runes(vector[SkillRunes]* runes, vector[int64_t]* basic_amp,
                      vector[int]* turns, size_t actor, bint hit) noexcept nogil:
    cdef SkillRunes* r = &runes[0][actor]
    if not r.amplify_stacks:
        return
    if hit:
        r.amplify_stacks = 0
        r.amplify_ready = turns[0][actor] + r.amplify_cd + 1
    else:
        basic_amp[0][actor] += r.amplify_stacks * r.amplify


cdef void dark_matter(vector[Unit]* units, vector[int]* delay,
                      vector[int]* immunity, size_t actor) noexcept nogil:
    cdef size_t i
    cdef Ratio p
    cdef int living = 0
    cdef int percent
    if not delay[0][actor]:
        return
    for i in range(units.size()):
        if not units[0][i].ally and alive(&units[0][i]):
            living += 1
    percent = delay[0][actor] * (100 if living == 1 else 80 if living <= 3 else 60) // 80
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]) or immunity[0][i]:
            continue
        p = units[0][i].progress
        units[0][i].progress = reduced(p.n * 100 - p.d * percent, p.d * 100)
        immunity[0][i] = 2


cdef void eternal_sun(vector[int64_t]* energy, vector[int64_t]* costs,
                      vector[int]* gain, vector[int]* cooldown, vector[int]* turns,
                      vector[int]* ready_at, size_t actor) noexcept nogil:
    if gain[0][actor] and turns[0][actor] >= ready_at[0][actor]:
        energy[0][actor] += gain[0][actor]
        if energy[0][actor] > costs[0][actor]:
            energy[0][actor] = costs[0][actor]
        ready_at[0][actor] = turns[0][actor] + cooldown[0][actor] + 1


cdef struct ShadeContext:
    size_t shade
    int expiry
    int trigger_turn
    uint32_t sources
    int completed
    int cap
    int* sp
    vector[int64_t]* energy
    vector[int64_t]* costs
    vector[int64_t]* max_hp
    vector[int64_t]* basic_amp
    vector[int]* turns
    vector[int]* stun
    vector[SkillRunes]* runes
    vector[vector[int64_t]]* shields
    vector[vector[PhysicalShred]]* physical_shred
    vector[vector[TimedPercent]]* shred
    RandomState* mechanic_rng
    RandomState* crit

cdef bint shade_proc(RandomState* rng, ShadeContext* ctx, vector[Unit]* units, int base) noexcept nogil:
    cdef int quarters = base * 4
    if ctx.shade != units.size() and alive(&units[0][ctx.shade]):
        quarters = rounded(quarters * 125, 100)
    if quarters % 4:
        return random_below(rng, 400) + 1 <= quarters
    return random_below(rng, 100) + 1 <= quarters // 4

cdef bint shade_attack(vector[Unit]* units, vector[vector[TimedPercent]]* vuln,
                        ShadeContext* ctx, vector[int64_t]* damage) noexcept nogil:
    cdef size_t i, j, actor = ctx.shade
    cdef int defense
    cdef int64_t raw
    cdef Unit attacker = units[0][actor], target
    cdef vector[int64_t] empty
    cdef Hit hit
    raw = rounded(rounded(attacker.attack, 4) * (100 + ctx.basic_amp[0][actor]), 100)
    ctx.basic_amp[0][actor] = 0
    for i in range(units.size()):
        if units[0][i].ally or not alive(&units[0][i]):
            continue
        target = units[0][i]
        defense = 0
        for j in range(ctx.physical_shred[0][i].size()):
            defense += ctx.physical_shred[0][i][j].percent
        target.physical = rounded(target.physical * (100 - defense), 100)
        target.magical = rounded(target.magical * (100 - sum_percent(&ctx.shred[0][i])), 100)
        target.vulnerability = sum_percent(&vuln[0][i])
        hit = resolve_hit(&attacker, &target, raw, MIXED, 0, ctx.crit, &empty)
        if hit.damage < 0:
            return False
        if damage != NULL:
            damage[0][i] = hit.applied
        units[0][i].hp = target.hp
        units[0][i].removed = target.removed
    return True

cdef void shade_finish(vector[Unit]* units, ShadeContext* ctx, bint hit) noexcept nogil:
    cdef size_t i, actor = ctx.shade
    if random_below(ctx.mechanic_rng, 100) + 1 <= 25:
        for i in range(units.size()):
            if not units[0][i].ally and alive(&units[0][i]):
                units[0][i].progress = reduced(units[0][i].progress.n * 4 - units[0][i].progress.d,
                                                units[0][i].progress.d * 4)
    basic_runes(ctx.runes, ctx.basic_amp, ctx.turns, actor, hit)
    if ctx.runes[0][actor].thorns_shield and ctx.turns[0][actor] >= ctx.runes[0][actor].thorns_ready:
        ctx.shields[0][actor].push_back(rounded(ctx.max_hp[0][actor] * ctx.runes[0][actor].thorns_shield, 400))
        ctx.runes[0][actor].thorns_ready = ctx.turns[0][actor] + ctx.runes[0][actor].thorns_cd + 1
    ctx.energy[0][actor] = min(ctx.costs[0][actor], ctx.energy[0][actor] + 10)
    ctx.sp[0] = min(ctx.cap, ctx.sp[0] + 1)

cdef bint after_native_attack(vector[Unit]* units, vector[int]* kinds, vector[int]* charges,
                              vector[vector[TimedPercent]]* vuln, size_t source, size_t center,
                              int shape, int quarters, RandomState* crit,
                              vector[int64_t]* max_hp, vector[int]* blood_expiry,
                              size_t logan, int64_t before, int64_t echo_lost,
                              size_t luna, vector[int]* luna_expiry, vector[int]* turns,
                              vector[int64_t]* damage, int deferred_echo,
                              size_t aurora, int field, vector[int]* glow_stacks,
                              vector[int]* glow_duration, ShadeContext* ctx) noexcept nogil:
    cdef size_t i, soul = units.size(), candidate, pass_id
    cdef int64_t shade_before
    cdef bint soul_triggered = False
    cdef int64_t after
    if logan == units.size() and luna == units.size() and aurora == units.size() and ctx.shade == units.size():
        return soul_follow(units, kinds, charges, vuln, source, center, shape, quarters, crit)
    transfer_attack_glow(units, glow_stacks, glow_duration, damage)
    blood_siphon(units, max_hp, blood_expiry, source, logan, before - enemy_health(units))
    if not luna_react(units, luna_expiry, turns, vuln, damage, max_hp, blood_expiry,
                      source, luna, logan, crit, glow_stacks, glow_duration):
        return False
    if deferred_echo and damage != NULL:
        if not deferred_echo_attack(units, damage, vuln, max_hp, blood_expiry,
                                    source, logan, deferred_echo, crit, glow_stacks, glow_duration):
            return False
    blood_siphon(units, max_hp, blood_expiry, source, logan, echo_lost)
    after = enemy_health(units)
    cdef int soul_charges = 0
    for i in range(units.size()):
        if kinds[0][i] == 10 and alive(&units[0][i]):
            soul = i
            soul_charges = charges[0][i]
            break
    reset_damage(damage)
    if not soul_follow(units, kinds, charges, vuln, source, center, shape, quarters, crit, damage):
        return False
    if soul != units.size() and charges[0][soul] < soul_charges:
        transfer_attack_glow(units, glow_stacks, glow_duration, damage)
        blood_siphon(units, max_hp, blood_expiry, soul, logan, after - enemy_health(units))
        if not luna_react(units, luna_expiry, turns, vuln, damage, max_hp, blood_expiry,
                          soul, luna, logan, crit, glow_stacks, glow_duration):
            return False
        soul_triggered = True
        aurora_trigger(units, soul, aurora, field)
    if ctx.shade != units.size() and ctx.expiry and alive(&units[0][ctx.shade]) and not ctx.stun[0][ctx.shade]:
        for pass_id in range(2):
            if pass_id == 0:
                if not soul_triggered:
                    continue
                candidate = soul
            else:
                candidate = source
            if not units[0][candidate].ally or candidate == ctx.shade:
                continue
            if ctx.trigger_turn != ctx.completed:
                ctx.trigger_turn = ctx.completed
                ctx.sources = 0
            if ctx.sources & (<uint32_t>1 << candidate):
                continue
            ctx.sources |= <uint32_t>1 << candidate
            shade_before = enemy_health(units)
            if not shade_before:
                continue
            reset_damage(damage)
            if not shade_attack(units, vuln, ctx, damage):
                return False
            if not after_native_attack(units, kinds, charges, vuln, ctx.shade, 0, 2, quarters,
                    crit, max_hp, blood_expiry, logan, shade_before, 0, luna, luna_expiry,
                    turns, damage, 0, aurora, field, glow_stacks, glow_duration, ctx):
                return False
            shade_finish(units, ctx, enemy_health(units) < shade_before)
    aurora_trigger(units, source, aurora, field)
    return True

cdef struct BattleSnapshot:
    Ratio elapsed
    int skill_points
    bint special_effects
    int field_remaining
    int shade_remaining

cdef inline int finish_snapshot(int result, Ratio* elapsed, int sp, BattleSnapshot* snapshot,
                                vector[int]* glow, vector[int]* luna, int field, int shade,
                                vector[int]* turns, size_t aurora, size_t shade_id) noexcept nogil:
    cdef size_t i
    snapshot.special_effects = False
    snapshot.field_remaining = field - turns[0][aurora] if field else 0
    snapshot.shade_remaining = shade - turns[0][shade_id] if shade else 0
    for i in range(glow.size()):
        if glow[0][i]:
            snapshot.special_effects = True
    for i in range(luna.size()):
        if luna[0][i]:
            snapshot.special_effects = True
    snapshot.elapsed = elapsed[0]
    snapshot.skill_points = sp
    return result

cdef int run_lily_enemies(vector[Unit]* units, vector[int]* kinds, vector[int]* stun,
                          vector[int]* bleed, vector[int]* boosts, vector[int64_t]* basic_amp, vector[int64_t]* max_hp,
                          vector[int]* sun, vector[int]* sun_cd, vector[int]* dark,
                          vector[int]* turns, vector[int]* sun_ready, vector[int]* immunity,
                          vector[SkillRunes]* runes, vector[vector[int64_t]]* shields,
                          vector[vector[PhysicalShred]]* physical_shred,
                          vector[vector[TimedPercent]]* attack_boosts, vector[vector[Slow]]* slows,
                          vector[int]* tidal_mode, vector[int]* hydration, vector[int]* charges,
                          vector[int]* marks, vector[int]* crit_stacks, vector[int]* crit_expiry,
                          vector[int]* blood_expiry, vector[int]* taunt_expiry,
                          vector[int64_t]* energy,
                        vector[int64_t]* costs, vector[int64_t]* base_magic,
                        vector[vector[TimedPercent]]* shred,
                        vector[vector[TimedPercent]]* vuln,
                        vector[int]* amp_turns, vector[uint32_t]* pending,
                        RandomState* crit, RandomState* enemy_rng,
                        RandomState* action_rng, RandomState* tie_rng, RandomState* target_rng, RandomState* mechanic_rng,
                        int ts_basic, int ts_skill, int ts_ult, int ts_stun,
                        int ts_shred_chance, int ts_shred, int ts_boost_chance, int ts_boost,
                        int angel_basic, int angel_aoe, int angel_blast, int angel_single,
                        int angel_slow, int angel_slow_turns, int angel_heal, int angel_emp_heal,
                        int angel_emp_turns, int angel_drain,
                        int soul_basic, int soul_follow_q, int soul_ult,
                        int dawn_basic_q, int dawn_energy, int dawn_sponsor, int dawn_sponsor_energy,
                        int dawn_invest_energy, int dawn_invest_sp, int dawn_count, int64_t cycle, int max_turns, int basic_weight,
                        int skill_weight, int ultimate_weight, int basic_quarters,
                        int skill_quarters, int ult_quarters, int penetration,
                        int shred_percent, int* completed_out, BattleSnapshot* snapshot) noexcept nogil:
    cdef Ratio elapsed
    cdef vector[Ratio] scratch
    cdef vector[size_t] ready, living, targets
    cdef vector[int64_t] empty_shields
    cdef vector[int64_t] reflections
    cdef Unit attacker, target, reflector
    cdef PhysicalShred item
    cdef int echo
    cdef Hit hit
    cdef size_t i, j, actor, target_id
    cdef int completed = 0, draw, sp = 3 + 2 * dawn_count, roll, kind, category, quarters, damage_kind, best, score, pos
    cdef int64_t total, heal, before_hp, after_hp
    cdef size_t source, logan = units.size()
    cdef size_t luna = units.size()
    cdef size_t aurora = units.size()
    cdef ShadeContext shade_ctx
    cdef int field_expiry = 0
    cdef vector[int] luna_expiry
    cdef vector[int] glow_stacks, glow_duration
    cdef vector[int64_t] damage_values
    cdef vector[int64_t]* damage_ptr = NULL
    cdef int64_t attack_before = 0, excluded = 0, executed = 0
    cdef int64_t raw
    cdef bint ally_alive, enemy_alive, changed
    shade_ctx.shade = units.size()
    elapsed.n = 0
    elapsed.d = 1
    for i in range(units.size()):
        if kinds[0][i] == 12:
            logan = i
        if kinds[0][i] == 13:
            luna = i
        if kinds[0][i] == 14:
            aurora = i
        if kinds[0][i] == 15:
            shade_ctx.shade = i
    glow_stacks.assign(units.size(), 0)
    glow_duration.assign(units.size(), 0)
    if luna != units.size():
        luna_expiry.assign(units.size(), 0)
    if luna != units.size() or aurora != units.size() or shade_ctx.shade != units.size():
        damage_values.assign(units.size(), -1)
        damage_ptr = &damage_values
    shade_ctx.expiry = 0
    shade_ctx.trigger_turn = -1
    shade_ctx.sources = 0
    shade_ctx.sp = &sp
    shade_ctx.cap = 5 + 2 * dawn_count
    shade_ctx.energy = energy
    shade_ctx.costs = costs
    shade_ctx.max_hp = max_hp
    shade_ctx.basic_amp = basic_amp
    shade_ctx.turns = turns
    shade_ctx.stun = stun
    shade_ctx.runes = runes
    shade_ctx.shields = shields
    shade_ctx.physical_shred = physical_shred
    shade_ctx.shred = shred
    shade_ctx.mechanic_rng = mechanic_rng
    shade_ctx.crit = crit
    while completed < max_turns:
        shade_ctx.completed = completed - 1
        for i in range(units.size()):
            units[0][i].shadow_bonus = 25 if shade_ctx.shade != units.size() and alive(&units[0][shade_ctx.shade]) else 0
        if field_expiry and not alive(&units[0][aurora]):
            field_expiry = 0
            set_aurora_field(units, 0)
        ally_alive = enemy_alive = False
        for i in range(units.size()):
            if alive(&units[0][i]):
                if units[0][i].ally:
                    ally_alive = True
                else:
                    enemy_alive = True
        if not ally_alive:
            return finish_snapshot(2 if enemy_alive else 1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
        if not enemy_alive:
            return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
        if not advance(units, cycle, &elapsed, &scratch):
            return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
        changed = False
        # Ultimates are checked at every turn boundary, including enemy turns.
        for i in range(units.size()):
            if not units[0][i].ally or not alive(&units[0][i]) or stun[0][i] or energy[0][i] < costs[0][i]:
                continue
            if kinds[0][i] == 7:
                # Investment cannot be selected without another living ally.
                j = 0
                while j < units.size() and (j == i or not units[0][j].ally or not alive(&units[0][j])):
                    j += 1
                if j == units.size():
                    continue
            if random_below(action_rng, 100) + 1 > ultimate_weight:
                continue
            excluded = executed = 0
            echo = 0
            reset_damage(damage_ptr)
            attack_before = enemy_health(units) if logan != units.size() else 0
            if kinds[0][i] == 15:
                energy[0][i] -= costs[0][i]
                shade_ctx.expiry = turns[0][i] + 2
                dark_matter(units, dark, immunity, i)
                changed = True
                continue
            if kinds[0][i] == 14:
                energy[0][i] -= costs[0][i]
                charges[0][i] = 3
                field_expiry = turns[0][i] + 3
                set_aurora_field(units, 25)
                progress_add(&units[0][i], 25)
                dark_matter(units, dark, immunity, i)
                changed = True
                continue
            if kinds[0][i] == 13:
                energy[0][i] -= costs[0][i]
                charges[0][i] = 2
                if not luna_attack(units, physical_shred, shred, vuln, basic_amp, i, 2, False,
                                   crit, 0, &excluded, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q,
                                           crit, max_hp, blood_expiry, logan, attack_before,
                                           excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                dark_matter(units, dark, immunity, i)
                changed = True
                if enemy_health(units) == 0:
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                continue
            if kinds[0][i] == 12:
                energy[0][i] -= costs[0][i]
                for j in range(units.size()):
                    if units[0][j].ally and alive(&units[0][j]):
                        blood_expiry[0][j] = turns[0][j] + 2
                if not angel_attack(units, shred, vuln, base_magic, amp_turns, pending, basic_amp,
                                    i, 0, 2, 5, crit, 0, False, NULL, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q,
                                           crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                for j in range(units.size()):
                    if not units[0][j].ally and alive(&units[0][j]):
                        taunt_expiry[0][j] = turns[0][j] + 3
                dark_matter(units, dark, immunity, i)
                changed = True
                if enemy_health(units) == 0:
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                continue
            if kinds[0][i] == 11:
                energy[0][i] -= costs[0][i]
                if not dylan_attack(units, marks, crit_stacks, max_hp, physical_shred, vuln,
                                    basic_amp, i, 0, 2, 5, False, 5, 10, 15, crit, 0, &excluded, &executed, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                progress_add(&units[0][i], 100)
                dark_matter(units, dark, immunity, i)
                changed = True
                if enemy_health(units) == 0:
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                continue
            if kinds[0][i] == 10:
                energy[0][i] -= costs[0][i]
                if not soul_attack(units, vuln, basic_amp, i, 0, 2, soul_ult, False, crit, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q, crit,
                                           max_hp, blood_expiry, logan, attack_before, 0, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                charges[0][i] = 5
                dark_matter(units, dark, immunity, i)
                changed = True
                enemy_alive = False
                for j in range(units.size()):
                    if not units[0][j].ally and alive(&units[0][j]):
                        enemy_alive = True
                        break
                if not enemy_alive:
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                continue
            if kinds[0][i] == 9:
                energy[0][i] -= costs[0][i]
                heal = rounded(units[0][i].hp * angel_drain, 100)
                if heal >= units[0][i].hp:
                    heal = units[0][i].hp - 1
                units[0][i].hp -= heal
                for j in range(units.size()):
                    if j != i and units[0][j].ally and alive(&units[0][j]):
                        units[0][j].hp += heal
                        if units[0][j].hp > max_hp[0][j]:
                            units[0][j].hp = max_hp[0][j]
                hydration[0][i] = angel_emp_turns
                dark_matter(units, dark, immunity, i)
                changed = True
                continue
            if kinds[0][i] == 8:
                energy[0][i] -= costs[0][i]
                if not tsunade_attack(units, physical_shred, attack_boosts, basic_amp, i, 0, 2,
                                      ts_ult, 0, False, crit, 0, NULL, damage_ptr, vuln):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if shade_proc(mechanic_rng, &shade_ctx, units, ts_boost_chance):
                    if attack_boosts[0][i].size() >= 2:
                        for j in range(attack_boosts[0][i].size()):
                            attack_boosts[0][i][j].turns = 2
                    else:
                        add_percent(&attack_boosts[0][i], ts_boost, 2)
                dark_matter(units, dark, immunity, i)
                changed = True
                enemy_alive = False
                for j in range(units.size()):
                    if not units[0][j].ally and alive(&units[0][j]):
                        enemy_alive = True
                        break
                if not enemy_alive:
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                continue
            if kinds[0][i] == 7:
                target_id = support_target(units, i, target_rng)
                energy[0][i] -= costs[0][i]
                units[0][target_id].progress = reduced(units[0][target_id].progress.n + units[0][target_id].progress.d,
                                                       units[0][target_id].progress.d)
                energy[0][target_id] += dawn_invest_energy
                if energy[0][target_id] > costs[0][target_id]:
                    energy[0][target_id] = costs[0][target_id]
                sp += dawn_invest_sp
                if sp > 5 + 2 * dawn_count:
                    sp = 5 + 2 * dawn_count
                dark_matter(units, dark, immunity, i)
                changed = True
                continue
            energy[0][i] -= costs[0][i]
            if not lily_attack(units, shred, vuln, amp_turns, pending, basic_amp, False, energy, base_magic,
                               i, ult_quarters, penetration, shred_percent, False, crit, 0, NULL, damage_ptr):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            if not after_native_attack(units, kinds, charges, vuln, i, 0, 2, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            if alive(&units[0][i]):
                amp_turns[0][i] = 2
                for j in range(units.size()):
                    if j != i and units[0][j].ally and alive(&units[0][j]):
                        pending[0][j] |= <uint32_t>1 << i
            dark_matter(units, dark, immunity, i)
            changed = True
            enemy_alive = False
            for j in range(units.size()):
                if not units[0][j].ally and alive(&units[0][j]):
                    enemy_alive = True
                    break
            if not enemy_alive:
                return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
        shade_ctx.completed = completed
        ready.clear()
        for i in range(units.size()):
            if alive(&units[0][i]) and units[0][i].progress.n >= units[0][i].progress.d:
                ready.push_back(i)
        if ready.empty():
            continue
        actor = ready[0] if ready.size() == 1 else ready[random_below(tie_rng, ready.size())]
        units[0][actor].progress = reduced(units[0][actor].progress.n - units[0][actor].progress.d,
                                          units[0][actor].progress.d)
        turns[0][actor] += 1
        if marks[0][actor]:
            marks[0][actor] -= 1
        if luna != units.size() and luna_expiry[actor] and turns[0][actor] >= luna_expiry[actor]:
            luna_expiry[actor] = 0
        if immunity[0][actor]:
            immunity[0][actor] -= 1
        j = 0
        while j < physical_shred[0][actor].size():
            physical_shred[0][actor][j].turns -= 1
            if physical_shred[0][actor][j].turns <= 0:
                physical_shred[0][actor].erase(physical_shred[0][actor].begin() + j)
            else:
                j += 1
        tick_percent(&shred[0][actor])
        tick_percent(&vuln[0][actor])
        if bleed[0][actor]:
            bleed[0][actor] -= 1
            source = 0
            while source < units.size() and kinds[0][source] != 6:
                source += 1
            if source == units.size():
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            attacker = units[0][source]
            target = units[0][actor]
            target.vulnerability = sum_percent(&vuln[0][actor])
            hit = resolve_hit(&attacker, &target, rounded(max_hp[0][actor] * 2, 100),
                              TRUE, 0, crit, &shields[0][actor])
            if hit.damage < 0:
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            units[0][actor].hp = target.hp
            if not alive(&units[0][actor]):
                completed += 1
                completed_out[0] = completed
                continue
        if glow_duration[actor] and alive(&units[0][actor]):
            attacker = units[0][aurora]
            attacker.critical_quarters = 0
            target = units[0][actor]
            target.vulnerability = sum_percent(&vuln[0][actor])
            hit = resolve_hit(&attacker, &target, rounded(max_hp[0][actor] * glow_stacks[actor], 100),
                              TRUE, 0, crit, &shields[0][actor])
            if hit.damage < 0:
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            units[0][actor].hp = target.hp
            units[0][actor].removed = target.removed
            blood_siphon(units, max_hp, blood_expiry, aurora, logan, hit.applied)
            if not alive(&units[0][actor]):
                transfer_glow(units, &glow_stacks, &glow_duration, actor)
                completed += 1
                completed_out[0] = completed
                continue
            glow_duration[actor] -= 1
            if not glow_duration[actor]:
                glow_stacks[actor] = 0
        if kinds[0][actor] == 9:
            heal = rounded(max_hp[0][actor] * (angel_emp_heal if hydration[0][actor] else angel_heal), 100)
            units[0][actor].hp += heal
            if units[0][actor].hp > max_hp[0][actor]:
                units[0][actor].hp = max_hp[0][actor]
            if hydration[0][actor]:
                hydration[0][actor] -= 1
        if stun[0][actor]:
            if actor == shade_ctx.shade and shade_ctx.expiry and turns[0][actor] >= shade_ctx.expiry:
                shade_ctx.expiry = 0
            if actor == aurora and field_expiry and turns[0][actor] >= field_expiry:
                field_expiry = 0
                set_aurora_field(units, 0)
            if blood_expiry[0][actor] and turns[0][actor] >= blood_expiry[0][actor]:
                blood_expiry[0][actor] = 0
            if taunt_expiry[0][actor] and turns[0][actor] >= taunt_expiry[0][actor]:
                taunt_expiry[0][actor] = 0
            if crit_expiry[0][actor] and turns[0][actor] >= crit_expiry[0][actor]:
                crit_stacks[0][actor] = crit_expiry[0][actor] = 0
            end_slow(&units[0][actor], &slows[0][actor])
            tick_percent(&attack_boosts[0][actor])
            stun[0][actor] -= 1
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
            completed += 1
            completed_out[0] = completed
            continue
        excluded = executed = 0
        echo = 0
        reset_damage(damage_ptr)
        attack_before = enemy_health(units) if logan != units.size() else 0
        if units[0][actor].ally and kinds[0][actor] == 15:
            draw = basic_weight + 1 if shade_ctx.expiry else random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if (sp > 0 or shade_ctx.expiry) and draw > basic_weight:
                if not shade_ctx.expiry:
                    sp -= 1
                heal = rounded(max_hp[0][actor], 10)
                for i in range(units.size()):
                    if units[0][i].ally and alive(&units[0][i]):
                        units[0][i].hp = min(max_hp[0][i], units[0][i].hp + heal)
                        energy[0][i] = min(costs[0][i], energy[0][i] + 5)
                energy[0][actor] = min(costs[0][actor], energy[0][actor] + 10)
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                before_hp = enemy_health(units)
                if not shade_attack(units, vuln, &shade_ctx, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q,
                        crit, max_hp, blood_expiry, logan, attack_before, 0, luna, &luna_expiry,
                        turns, damage_ptr, 0, aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                shade_finish(units, &shade_ctx, enemy_health(units) < before_hp)
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        if units[0][actor].ally and kinds[0][actor] == 14:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 or charges[0][actor] else 0)) + 1
            if (sp > 0 or charges[0][actor]) and draw > basic_weight:
                if charges[0][actor]:
                    charges[0][actor] -= 1
                else:
                    sp -= 1
                for i in range(units.size()):
                    if not units[0][i].ally and alive(&units[0][i]):
                        glow_stacks[i] = min(10, glow_stacks[i] + 1)
                        glow_duration[i] = 2
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                before_hp = enemy_health(units)
                if not soul_attack(units, vuln, basic_amp, actor, 0, 2, 2, True, crit, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q,
                                           crit, max_hp, blood_expiry, logan, attack_before, 0,
                                           luna, &luna_expiry, turns, damage_ptr, 0, aurora, field_expiry,
                                           &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, enemy_health(units) < before_hp)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp = min(5 + 2 * dawn_count, sp + 1)
            energy[0][actor] = min(costs[0][actor], energy[0][actor])
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] == 13 and charges[0][actor]:
            charges[0][actor] -= 1
            if not luna_attack(units, physical_shred, shred, vuln, basic_amp, actor, 2, False,
                               crit, 0, &excluded, damage_ptr):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q,
                                       crit, max_hp, blood_expiry, logan, attack_before,
                                       excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            if enemy_health(units) == 0:
                completed += 1
                completed_out[0] = completed
                return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            reset_damage(damage_ptr)
            attack_before = enemy_health(units) if logan != units.size() else 0
            excluded = executed = 0
        if units[0][actor].ally and kinds[0][actor] == 13:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if sp > 0 and draw > basic_weight:
                sp -= 1
                echo = runes[0][actor].aftermath if turns[0][actor] >= runes[0][actor].aftermath_ready else 0
                if not luna_attack(units, physical_shred, shred, vuln, basic_amp, actor, 4, False,
                                   crit, (0 if damage_ptr != NULL else echo), &excluded, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q,
                                           crit, max_hp, blood_expiry, logan, attack_before,
                                           excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                luna_exposed(units, vuln)
                if echo:
                    runes[0][actor].aftermath_ready = turns[0][actor] + runes[0][actor].aftermath_cd + 1
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                before_hp = enemy_health(units)
                if not luna_attack(units, physical_shred, shred, vuln, basic_amp, actor, 3, True,
                                   crit, 0, &excluded, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q,
                                           crit, max_hp, blood_expiry, logan, attack_before,
                                           excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, enemy_health(units) < before_hp)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp = min(5 + 2 * dawn_count, sp + 1)
            energy[0][actor] = min(costs[0][actor], energy[0][actor])
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] == 12:
            heal = rounded(max_hp[0][actor], 5)
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 and units[0][actor].hp > heal else 0)) + 1
            if sp > 0 and units[0][actor].hp > heal and draw > basic_weight:
                sp -= 1
                units[0][actor].hp -= heal
                for i in range(units.size()):
                    if units[0][i].ally and alive(&units[0][i]):
                        shields[0][i].push_back(heal)
                j = 0
                while j < units.size() and (j == actor or not units[0][j].ally or not alive(&units[0][j])):
                    j += 1
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, j < units.size())
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                target_id = blast_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                before_hp = enemy_health(units)
                if not angel_attack(units, shred, vuln, base_magic, amp_turns, pending, basic_amp,
                                    actor, target_id, 1, 2, crit, 0, True, NULL, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 1,
                                           soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, enemy_health(units) < before_hp)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp = min(5 + 2 * dawn_count, sp + 1)
            energy[0][actor] = min(costs[0][actor], energy[0][actor])
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] == 11:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if sp > 0 and draw > basic_weight:
                sp -= 1
                target_id = single_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                echo = runes[0][actor].aftermath if turns[0][actor] >= runes[0][actor].aftermath_ready else 0
                if not dylan_attack(units, marks, crit_stacks, max_hp, physical_shred, vuln,
                                    basic_amp, actor, target_id, 0, 4 if marks[0][target_id] else 8,
                                    False, 5, 10, 15, crit, (0 if damage_ptr != NULL else echo), &excluded, &executed, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if echo:
                    runes[0][actor].aftermath_ready = turns[0][actor] + runes[0][actor].aftermath_cd + 1
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 0, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                target_id = blast_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                before_hp = 0
                for i in range(units.size()):
                    if not units[0][i].ally:
                        before_hp += units[0][i].hp
                if not dylan_attack(units, marks, crit_stacks, max_hp, physical_shred, vuln,
                                    basic_amp, actor, target_id, 1, 2, True, 5, 10, 15, crit, 0, &excluded, &executed, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 1, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                after_hp = 0
                for i in range(units.size()):
                    if not units[0][i].ally:
                        after_hp += units[0][i].hp
                basic_runes(runes, basic_amp, turns, actor, after_hp < before_hp)
                crit_stacks[0][actor] = min(4, crit_stacks[0][actor] + 1)
                crit_expiry[0][actor] = turns[0][actor] + 2
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp = min(5 + 2 * dawn_count, sp + 1)
            energy[0][actor] = min(costs[0][actor], energy[0][actor])
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] == 10:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            roll = 0
            if sp > 0 and draw > basic_weight:
                j = 0
                if sp >= 1: j += 40
                if sp >= 3: j += 30
                if sp >= 5: j += 20
                draw = random_below(action_rng, j) + 1
                roll = 1 if draw <= 40 else 3 if draw <= 70 else 5
                for j in range(roll):
                    sp -= 1
                    energy[0][actor] += 20
                    if energy[0][actor] > costs[0][actor]:
                        energy[0][actor] = costs[0][actor]
                    skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                    eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            target_id = single_enemy(units, target_rng)
            if target_id == units.size():
                return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            before_hp = 0
            for i in range(units.size()):
                if not units[0][i].ally:
                    before_hp += units[0][i].hp
            if not soul_attack(units, vuln, basic_amp, actor, target_id,
                               2 if roll >= 5 else 1 if roll >= 3 else 0, soul_basic * (1 + roll), True, crit, damage_ptr):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            if not after_native_attack(units, kinds, charges, vuln, actor, target_id,
                                       2 if roll >= 5 else 1 if roll >= 3 else 0, soul_follow_q, crit,
                                       max_hp, blood_expiry, logan, attack_before, 0, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            after_hp = 0
            for i in range(units.size()):
                if not units[0][i].ally:
                    after_hp += units[0][i].hp
            basic_runes(runes, basic_amp, turns, actor, after_hp < before_hp)
            if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
            energy[0][actor] += 10
            if energy[0][actor] > costs[0][actor]:
                energy[0][actor] = costs[0][actor]
            sp += 1
            if sp > 5 + 2 * dawn_count:
                sp = 5 + 2 * dawn_count
        elif units[0][actor].ally and kinds[0][actor] == 9:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if sp > 0 and draw > basic_weight:
                sp -= 1
                category = tidal_mode[0][actor]
                target_id = 0
                if category == 1:
                    target_id = blast_enemy(units, target_rng)
                elif category == 2:
                    target_id = single_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                echo = runes[0][actor].aftermath if turns[0][actor] >= runes[0][actor].aftermath_ready else 0
                if not angel_attack(units, shred, vuln, base_magic, amp_turns, pending, basic_amp,
                                    actor, target_id, 2 if category == 0 else 1 if category == 1 else 0,
                                    angel_aoe if category == 0 else angel_blast if category == 1 else angel_single,
                                    crit, (0 if damage_ptr != NULL else echo), False, &excluded, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 2 if category == 0 else 1 if category == 1 else 0, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if echo:
                    runes[0][actor].aftermath_ready = turns[0][actor] + runes[0][actor].aftermath_cd + 1
                tidal_mode[0][actor] = (category + 1) % 3
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                target_id = single_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                before_hp = units[0][target_id].hp
                if not angel_attack(units, shred, vuln, base_magic, amp_turns, pending, basic_amp,
                                    actor, target_id, 0, angel_basic, crit, 0, True, NULL, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 0, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, units[0][target_id].hp < before_hp)
                if alive(&units[0][target_id]):
                    slow_target(units, slows, target_id, actor, angel_slow, angel_slow_turns)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp += 1
                if sp > 5 + 2 * dawn_count:
                    sp = 5 + 2 * dawn_count
            if energy[0][actor] > costs[0][actor]:
                energy[0][actor] = costs[0][actor]
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] == 8:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if sp > 0 and draw > basic_weight:
                sp -= 1
                target_id = blast_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                echo = runes[0][actor].aftermath if turns[0][actor] >= runes[0][actor].aftermath_ready else 0
                if not tsunade_attack(units, physical_shred, attack_boosts, basic_amp, actor,
                                      target_id, 1, ts_skill, ts_shred, False, crit, (0 if damage_ptr != NULL else echo), &excluded, damage_ptr, vuln):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 1, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if shade_proc(mechanic_rng, &shade_ctx, units, ts_shred_chance):
                    for i in range(units.size()):
                        if units[0][i].ally or not alive(&units[0][i]) or i + 1 < target_id or i > target_id + 1:
                            continue
                        score = 0
                        for j in range(physical_shred[0][i].size()):
                            if physical_shred[0][i][j].source == actor:
                                score += 1
                        if score >= 2:
                            for j in range(physical_shred[0][i].size()):
                                if physical_shred[0][i][j].source == actor:
                                    physical_shred[0][i][j].turns = 2
                        else:
                            item.source = actor
                            item.percent = ts_shred
                            item.turns = 2
                            physical_shred[0][i].push_back(item)
                if echo:
                    runes[0][actor].aftermath_ready = turns[0][actor] + runes[0][actor].aftermath_cd + 1
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                target_id = single_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                before_hp = units[0][target_id].hp
                if not tsunade_attack(units, physical_shred, attack_boosts, basic_amp, actor,
                                      target_id, 0, ts_basic, 0, False, crit, 0, NULL, damage_ptr, vuln):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 0, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, units[0][target_id].hp < before_hp)
                if alive(&units[0][target_id]) and not stun[0][target_id]:
                    if shade_proc(mechanic_rng, &shade_ctx, units, ts_stun):
                        stun[0][target_id] = 1
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
                sp += 1
                if sp > 5 + 2 * dawn_count:
                    sp = 5 + 2 * dawn_count
            if energy[0][actor] > costs[0][actor]:
                energy[0][actor] = costs[0][actor]
            tick_percent(&attack_boosts[0][actor])
        elif units[0][actor].ally and kinds[0][actor] == 7:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            target_id = units.size()
            if sp > 0 and draw > basic_weight:
                target_id = support_target(units, actor, target_rng)
            if target_id != units.size():
                basic_amp[0][target_id] += dawn_sponsor
                energy[0][actor] += dawn_sponsor_energy
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, True)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                target_id = single_enemy(units, target_rng)
                if target_id == units.size():
                    return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                before_hp = units[0][target_id].hp
                if not dawn_basic(units, shred, vuln, base_magic, amp_turns, pending,
                                  basic_amp, actor, target_id, dawn_basic_q, crit, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, target_id, 0, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, units[0][target_id].hp < before_hp)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += dawn_energy
                sp += 1
                if sp > 5 + 2 * dawn_count:
                    sp = 5 + 2 * dawn_count
            if energy[0][actor] > costs[0][actor]:
                energy[0][actor] = costs[0][actor]
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif units[0][actor].ally and kinds[0][actor] != 14 and kinds[0][actor] != 15:
            draw = random_below(action_rng, basic_weight + (skill_weight if sp > 0 else 0)) + 1
            if sp > 0 and draw > basic_weight:
                sp -= 1
                echo = 0
                if turns[0][actor] >= runes[0][actor].aftermath_ready:
                    echo = runes[0][actor].aftermath
                if not lily_attack(units, shred, vuln, amp_turns, pending, basic_amp, False, energy, base_magic,
                                   actor, skill_quarters, penetration, shred_percent, True, crit, (0 if damage_ptr != NULL else echo), &excluded, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                if echo:
                    runes[0][actor].aftermath_ready = turns[0][actor] + runes[0][actor].aftermath_cd + 1
                energy[0][actor] += 20
                skill_runes(units, runes, basic_amp, turns, actor, &sp, 5 + 2 * dawn_count, False)
                eternal_sun(energy, costs, sun, sun_cd, turns, sun_ready, actor)
            else:
                sp += 1
                if sp > 5 + 2 * dawn_count:
                    sp = 5 + 2 * dawn_count
                before_hp = 0
                for i in range(units.size()):
                    if not units[0][i].ally:
                        before_hp += units[0][i].hp
                if not lily_attack(units, shred, vuln, amp_turns, pending, basic_amp, True, energy, base_magic,
                                   actor, basic_quarters, penetration, shred_percent, False, crit, 0, NULL, damage_ptr):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                after_hp = 0
                for i in range(units.size()):
                    if not units[0][i].ally:
                        after_hp += units[0][i].hp
                if not after_native_attack(units, kinds, charges, vuln, actor, 0, 2, soul_follow_q, crit, max_hp, blood_expiry, logan, attack_before - excluded - executed, excluded, luna, &luna_expiry, turns, damage_ptr, (echo if damage_ptr != NULL else 0), aurora, field_expiry, &glow_stacks, &glow_duration, &shade_ctx):
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                basic_runes(runes, basic_amp, turns, actor, after_hp < before_hp)
                if runes[0][actor].thorns_shield and turns[0][actor] >= runes[0][actor].thorns_ready:
                    shields[0][actor].push_back(rounded(max_hp[0][actor] * runes[0][actor].thorns_shield, 400))
                    runes[0][actor].thorns_ready = turns[0][actor] + runes[0][actor].thorns_cd + 1
                energy[0][actor] += 10
            if energy[0][actor] > costs[0][actor]:
                energy[0][actor] = costs[0][actor]
            if amp_turns[0][actor]:
                amp_turns[0][actor] -= 1
        elif not units[0][actor].ally:
            kind = kinds[0][actor]
            category = random_below(enemy_rng, 60 if kind <= 3 else 90 if kind <= 5 else 100) + 1
            living.clear()
            for i in range(units.size()):
                if units[0][i].ally and alive(&units[0][i]):
                    living.push_back(i)
            if living.empty():
                return finish_snapshot(2, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
            targets.clear()
            if kind == 6 and category > 90:
                for i in range(living.size()):
                    targets.push_back(living[i])
                quarters, damage_kind = 7, PHYSICAL
            elif kind >= 4 and (kind != 6 or category > 60):
                # Blast centers maximize the number of living adjacent targets.
                ready.clear()
                best = -1
                for i in range(living.size()):
                    pos = living[i]
                    score = 1
                    if pos > 0 and units[0][pos - 1].ally and alive(&units[0][pos - 1]):
                        score += 1
                    if pos + 1 < units.size() and units[0][pos + 1].ally and alive(&units[0][pos + 1]):
                        score += 1
                    if score > best:
                        ready.clear()
                        best = score
                    if score == best:
                        ready.push_back(pos)
                target_id = ready[random_below(enemy_rng, ready.size())]
                for i in range(living.size()):
                    if living[i] + 1 >= target_id and living[i] <= target_id + 1:
                        targets.push_back(living[i])
                quarters = 4 if category > 60 else 3
                damage_kind = MAGICAL if kind == 5 else PHYSICAL
            else:
                target_id = living[random_below(enemy_rng, living.size())]
                targets.push_back(target_id)
                quarters = 4
                damage_kind = MIXED if kind == 1 else PHYSICAL if kind in (2, 6) else MAGICAL
            if not (kind == 6 and category > 90) and taunt_expiry[0][actor] and logan != units.size():
                if alive(&units[0][logan]) and shade_proc(enemy_rng, &shade_ctx, units, 25):
                    target_id = logan
                    targets.clear()
                    if kind >= 4 and (kind != 6 or category > 60):
                        for i in range(living.size()):
                            if living[i] + 1 >= target_id and living[i] <= target_id + 1:
                                targets.push_back(living[i])
                    else:
                        targets.push_back(target_id)
            attacker = units[0][actor]
            if boosts[0][actor]:
                attacker.attack = rounded(attacker.attack * (100 + 10 * boosts[0][actor]), 100)
            raw = rounded(attacker.attack * quarters, 4)
            total = 0
            reflections.clear()
            for j in range(targets.size()):
                target_id = targets[j]
                target = units[0][target_id]
                target.vulnerability = sum_percent(&vuln[0][target_id])
                hit = resolve_hit(&attacker, &target, raw, damage_kind, 25 if kind == 6 else 0,
                                  crit, &shields[0][target_id])
                if hit.damage < 0:
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                total += hit.applied
                reflections.push_back(rounded(hit.absorbed * runes[0][target_id].thorns_reflect, 400))
                units[0][target_id].hp = target.hp
                energy[0][target_id] = min(costs[0][target_id], energy[0][target_id] + 5)
                # Allies are downed at zero HP. Only enemies are removed.
                units[0][target_id].removed = False
            for j in range(targets.size()):
                if kinds[0][targets[j]] == 8 and alive(&units[0][targets[j]]):
                    progress_add(&units[0][targets[j]], 10)
                if not reflections[j] or not alive(&units[0][actor]):
                    continue
                target = units[0][actor]
                target.vulnerability = sum_percent(&vuln[0][actor])
                reflector = units[0][targets[j]]
                reflector.critical_quarters = 0
                hit = resolve_hit(&reflector, &target, reflections[j], TRUE, 0, crit, &shields[0][actor])
                if hit.damage < 0:
                    return finish_snapshot(-3, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
                units[0][actor].hp = target.hp
                units[0][actor].removed = target.removed
                blood_siphon(units, max_hp, blood_expiry, targets[j], logan, hit.applied)
                transfer_glow(units, &glow_stacks, &glow_duration, actor)
            if kind == 1:
                roll = random_below(enemy_rng, 100) + 1
                target_id = targets[0]
                if roll <= 15 and alive(&units[0][target_id]) and not stun[0][target_id]:
                    stun[0][target_id] = 1
            elif kind == 2 and alive(&units[0][actor]):
                roll = random_below(enemy_rng, 100) + 1
                if roll <= 25:
                    units[0][actor].progress = reduced(
                        units[0][actor].progress.n * 2 + units[0][actor].progress.d,
                        units[0][actor].progress.d * 2)
            elif kind == 3:
                target_id = targets[0]
                if alive(&units[0][target_id]):
                    add_percent(&vuln[0][target_id], 20, 2)
            elif kind == 4 and category > 60 and alive(&units[0][actor]):
                if boosts[0][actor] < 5:
                    boosts[0][actor] += 1
            elif kind == 5 and category > 60 and alive(&units[0][actor]):
                heal = rounded(total * 20, 100)
                units[0][actor].hp += heal
                if units[0][actor].hp > max_hp[0][actor]:
                    units[0][actor].hp = max_hp[0][actor]
            elif kind == 6 and 60 < category <= 90:
                for j in range(targets.size()):
                    target_id = targets[j]
                    if alive(&units[0][target_id]) and bleed[0][target_id] < 2:
                        bleed[0][target_id] += 1
            elif kind == 6 and category > 90 and alive(&units[0][actor]):
                units[0][actor].hp -= rounded(max_hp[0][actor] * 10, 100)
                if units[0][actor].hp <= 0:
                    units[0][actor].hp = 0
                    units[0][actor].removed = True
                    transfer_glow(units, &glow_stacks, &glow_duration, actor)
        end_slow(&units[0][actor], &slows[0][actor])
        if actor == shade_ctx.shade and shade_ctx.expiry and turns[0][actor] >= shade_ctx.expiry:
            shade_ctx.expiry = 0
        if actor == aurora and field_expiry and turns[0][actor] >= field_expiry:
            field_expiry = 0
            set_aurora_field(units, 0)
        if blood_expiry[0][actor] and turns[0][actor] >= blood_expiry[0][actor]:
            blood_expiry[0][actor] = 0
        if taunt_expiry[0][actor] and turns[0][actor] >= taunt_expiry[0][actor]:
            taunt_expiry[0][actor] = 0
        if crit_expiry[0][actor] and turns[0][actor] >= crit_expiry[0][actor]:
            crit_stacks[0][actor] = crit_expiry[0][actor] = 0
        completed += 1
        completed_out[0] = completed
    ally_alive = enemy_alive = False
    for i in range(units.size()):
        if alive(&units[0][i]):
            if units[0][i].ally:
                ally_alive = True
            else:
                enemy_alive = True
    if not enemy_alive:
        return finish_snapshot(1, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
    if not ally_alive:
        return finish_snapshot(2, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)
    return finish_snapshot(0, &elapsed, sp, snapshot, &glow_duration, &luna_expiry, field_expiry, shade_ctx.expiry, turns, aurora, shade_ctx.shade)


cdef void load_random(RandomState* rng, object seed) except *:
    import random
    cdef object state = random.Random(seed).getstate()[1]
    cdef int i
    for i in range(624):
        rng.words[i] = state[i]
    rng.pos = state[624]


def run_lily_enemy_battle(rows, int cycle, seed, int max_turns, profile, tuning, dawn_tuning=None, ts_tuning=None, angel_tuning=None, soul_tuning=None, bint snapshot=False):
    """Run Lily and Dawn against Phase 1 enemies entirely in native code.

    The caller validates the roster, rune and mechanic restrictions.
    """
    cdef NativeCombatCore core
    cdef BattleSnapshot final_snapshot
    cdef vector[Unit] units
    cdef vector[int64_t] energy, costs, magic
    cdef vector[vector[TimedPercent]] shred, vuln
    cdef vector[vector[TimedPercent]] empty_status
    cdef vector[vector[int64_t]] unused
    cdef vector[int] amp, kinds, stun, bleed, boosts, sun, sun_cd, dark, turns, sun_ready, immunity
    cdef vector[int64_t] max_hp, basic_amp
    cdef vector[SkillRunes] runes
    cdef vector[vector[Slow]] slows
    cdef vector[int] tidal_mode, hydration, charges
    cdef vector[int] marks, crit_stacks, crit_expiry
    cdef vector[int] blood_expiry, taunt_expiry
    cdef vector[vector[PhysicalShred]] physical_shred
    cdef vector[vector[TimedPercent]] attack_boosts
    cdef vector[vector[int64_t]] shields
    cdef SkillRunes rune
    cdef vector[uint32_t] pending
    cdef RandomState critical, enemy_rng, action_rng, tie_rng, target_rng, mechanic_rng
    cdef Unit u
    cdef int64_t cost
    cdef size_t i
    cdef int result, completed = 0, cycle_native = cycle, limit = max_turns
    cdef int bw = profile["basic"], sw = profile["skill"], uw = profile["ultimate"]
    cdef int bq = tuning["basic_quarters"], sq = tuning["skill_quarters"]
    cdef int uq = tuning["ultimate_quarters"], pen = tuning["magical_penetration"]
    cdef int shred_pct = tuning["shred"]
    if soul_tuning is None:
        soul_tuning = dict(basic_quarters=3, follow_up_quarters=1, ultimate_quarters=5)
    cdef int sb = soul_tuning["basic_quarters"], sf = soul_tuning["follow_up_quarters"], su = soul_tuning["ultimate_quarters"]
    if not all(0 <= v <= 100 for v in (sb, sf, su)):
        raise ValueError("Soul tuning outside native range")
    if angel_tuning is None:
        angel_tuning = dict(basic_quarters=3, tidal_aoe_quarters=2, tidal_blast_quarters=5,
                            tidal_single_quarters=8, slow=25, slow_turns=2, hydration=5,
                            empowered_hydration=10, hydration_turns=2, drain=25)
    cdef int ab = angel_tuning["basic_quarters"], aa = angel_tuning["tidal_aoe_quarters"]
    cdef int abl = angel_tuning["tidal_blast_quarters"], asi = angel_tuning["tidal_single_quarters"]
    cdef int asl = angel_tuning["slow"], ast = angel_tuning["slow_turns"]
    cdef int ah = angel_tuning["hydration"], aeh = angel_tuning["empowered_hydration"]
    cdef int aet = angel_tuning["hydration_turns"], ad = angel_tuning["drain"]
    if not all(0 <= v <= 100 for v in (ab, aa, abl, asi, asl, ast, ah, aeh, aet, ad)):
        raise ValueError("Angel tuning outside native range")
    if ts_tuning is None:
        ts_tuning = dict(basic_quarters=3, skill_quarters=4, ultimate_quarters=5,
                         stun_chance=40, shred_chance=40, shred=25, boost_chance=40, attack_boost=20)
    cdef int tb = ts_tuning["basic_quarters"], ts = ts_tuning["skill_quarters"], tu = ts_tuning["ultimate_quarters"]
    cdef int t_stun = ts_tuning["stun_chance"], t_sc = ts_tuning["shred_chance"], t_sh = ts_tuning["shred"]
    cdef int t_bc = ts_tuning["boost_chance"], t_bo = ts_tuning["attack_boost"]
    if not all(0 <= v <= 100 for v in (tb, ts, tu, t_stun, t_sc, t_sh, t_bc, t_bo)):
        raise ValueError("Tsunade tuning outside native range")
    if dawn_tuning is None:
        dawn_tuning = {"basic_quarters": 4, "basic_energy": 20, "sponsor": 100,
                       "sponsor_energy": 20, "investment_energy": 20, "investment_sp": 3,
                       "trust_fund_sp": 2}
    cdef int dbq = dawn_tuning["basic_quarters"], de = dawn_tuning["basic_energy"]
    cdef int ds = dawn_tuning["sponsor"], dse = dawn_tuning["sponsor_energy"]
    cdef int die = dawn_tuning["investment_energy"], dis = dawn_tuning["investment_sp"]
    cdef int dc = 0
    if dawn_tuning["trust_fund_sp"] != 2 or not all(0 <= v <= 100 for v in (dbq, de, ds, dse, die, dis)):
        raise ValueError("Dawn tuning outside native range")
    if len(rows) > 16 or not 0 < cycle <= 1000000 or not 0 <= limit <= 10000000:
        raise ValueError("battle outside native range")
    if not 0 < bw <= 1000000 or not 0 < sw <= 1000000 or not 0 <= uw <= 100:
        raise ValueError("profile outside native range")
    if not 0 <= bq <= 100 or not 0 <= sq <= 100 or not 0 <= uq <= 100 or not 0 <= pen <= 100 or not 0 < shred_pct <= 100:
        raise ValueError("tuning outside native range")
    for row in rows:
        u.hp = row["hp"]
        u.attack = row["attack"]
        u.target_attack = row.get("target_attack", u.attack)
        u.armor_n = row.get("armor_n", 1)
        u.armor_d = row.get("armor_d", 1)
        u.armor_offset = row.get("armor_offset", 0)
        u.physical = row["physical"]
        u.magical = row["magical"]
        u.speed = row["speed"]
        u.base_speed = row.get("base_speed", u.speed)
        u.speed_boost = row.get("speed_boost", 0)
        u.critical_quarters = row["critical_quarters"]
        u.critical_n = row.get("critical_n", 3)
        u.critical_d = row.get("critical_d", 2)
        u.field_percent = 0
        u.shadow_bonus = 0
        u.ally = bool(row["ally"])
        u.removed = False
        u.fortified = row["fortified"]
        u.vulnerability = 0
        u.progress.n = 0
        u.progress.d = 1
        if row["kind"] == 8:
            progress_add(&u, 25)
        cost = row["cost"]
        if (not 0 < u.hp <= 1000000 or not 0 <= u.attack <= 1000000
                or not -1000000 <= u.physical <= 1000000
                or not -1000000 <= u.magical <= 1000000 or not 0 < u.speed <= 1000
                or not 0 <= u.critical_quarters <= 400 or not 0 < cost <= 1000000
                or not 0 < u.critical_n <= 10000 or not 0 < u.critical_d <= 10000):
            raise ValueError("unit outside native range")
        units.push_back(u)
        kinds.push_back(row["kind"])
        if row["kind"] == 7:
            dc += 1
        basic_amp.push_back(0)
        rune.amplify = row.get("amplify", 0)
        rune.amplify_cd = row.get("amplify_cd", 1)
        rune.amplify_ready = rune.amplify_stacks = 0
        rune.recycle = row.get("recycle", 0)
        rune.recycle_cd = row.get("recycle_cd", 2)
        rune.recycle_ready = 0
        rune.unity = row.get("unity", 0)
        rune.unity_cd = row.get("unity_cd", 2)
        rune.unity_ready = 0
        rune.aftermath = row.get("aftermath_echo", 0)
        rune.aftermath_cd = row.get("aftermath_cd", 1)
        rune.aftermath_ready = 0
        rune.thorns_shield = row.get("thorns_shield", 0)
        rune.thorns_reflect = row.get("thorns_reflect", 0)
        rune.thorns_cd = row.get("thorns_cd", 2)
        rune.thorns_ready = 0
        runes.push_back(rune)
        shields.push_back(vector[int64_t]())
        slows.push_back(vector[Slow]())
        tidal_mode.push_back(0)
        hydration.push_back(0)
        marks.push_back(0)
        crit_stacks.push_back(0)
        crit_expiry.push_back(0)
        blood_expiry.push_back(0)
        taunt_expiry.push_back(0)
        if row["kind"] == 10:
            charges.push_back(5)
        elif row["kind"] == 14:
            charges.push_back(3)
        else:
            charges.push_back(0)
        physical_shred.push_back(vector[PhysicalShred]())
        attack_boosts.push_back(vector[TimedPercent]())
        sun.push_back(row.get("sun_energy", 0))
        sun_cd.push_back(row.get("sun_cooldown", 1))
        dark.push_back(row.get("dark_delay", 0))
        turns.push_back(0)
        sun_ready.push_back(0)
        immunity.push_back(0)
        stun.push_back(0)
        bleed.push_back(0)
        boosts.push_back(0)
        max_hp.push_back(u.hp)
        magic.push_back(u.magical)
        costs.push_back(cost)
        energy.push_back(row.get("starting_energy", rounded(cost * 40, 100)) if u.ally else 0)
        amp.push_back(0)
        pending.push_back(0)
        shred.push_back(vector[TimedPercent]())
        vuln.push_back(vector[TimedPercent]())
    if units.empty():
        raise ValueError("empty battle")
    load_random(&critical, seed + 5000123)
    load_random(&enemy_rng, seed)
    load_random(&action_rng, seed + 1000003)
    load_random(&tie_rng, seed + 3000091)
    load_random(&target_rng, seed + 2000033)
    load_random(&mechanic_rng, seed + 4000099)
    with nogil:
        result = run_lily_enemies(&units, &kinds, &stun, &bleed, &boosts, &basic_amp, &max_hp, &sun, &sun_cd, &dark, &turns, &sun_ready, &immunity, &runes, &shields, &physical_shred, &attack_boosts, &slows, &tidal_mode, &hydration, &charges, &marks, &crit_stacks, &crit_expiry, &blood_expiry, &taunt_expiry, &energy, &costs, &magic, &shred, &vuln,
                               &amp, &pending, &critical, &enemy_rng, &action_rng,
                               &tie_rng, &target_rng, &mechanic_rng, tb, ts, tu, t_stun, t_sc, t_sh, t_bc, t_bo, ab, aa, abl, asi, asl, ast, ah, aeh, aet, ad, sb, sf, su, dbq, de, ds, dse, die, dis, dc, cycle_native, limit, bw, sw, uw, bq, sq, uq,
                               pen, shred_pct, &completed, &final_snapshot)
    if snapshot and result != -3:
        if final_snapshot.special_effects:
            return None
        shade_alive = False
        for i in range(units.size()):
            if kinds[i] == 15 and alive(&units[i]):
                shade_alive = True
            if ((kinds[i] == 14 and final_snapshot.field_remaining)
                    or (kinds[i] == 15 and final_snapshot.shade_remaining)) and not alive(&units[i]):
                return None
        # Effect instance identifiers belong to the full event engine. Only
        # export states with no live effects that need those identifiers.
        for i in range(units.size()):
            if (boosts[i] or marks[i] or crit_stacks[i]
                    or blood_expiry[i] or taunt_expiry[i] or shields[i].size()
                    or physical_shred[i].size() or attack_boosts[i].size() or slows[i].size()
                    or shred[i].size() or vuln[i].size()):
                return None
        return (("ally_victory" if result == 1 else "enemy_victory" if result == 2 else "turn_limit"),
                completed, final_snapshot.elapsed.n, final_snapshot.elapsed.d,
                final_snapshot.skill_points, final_snapshot.field_remaining, final_snapshot.shade_remaining,
                [(units[i].hp, energy[i], units[i].attack, units[i].speed,
                  units[i].progress.n, units[i].progress.d, bool(units[i].removed),
                  charges[i], tidal_mode[i], hydration[i],
                  rounded(units[i].critical_quarters * (125 if shade_alive and units[i].ally else 100), 100),
                  stun[i], bleed[i], basic_amp[i], bin(pending[i]).count("1") * 25,
                  {"amplify": runes[i].amplify_ready - turns[i],
                   "recycle": runes[i].recycle_ready - turns[i],
                   "unity": runes[i].unity_ready - turns[i],
                   "aftermath": runes[i].aftermath_ready - turns[i],
                   "thorns": runes[i].thorns_ready - turns[i],
                   "eternal_sun": sun_ready[i] - turns[i]})
                 for i in range(units.size())])
    if result == -3:
        raise OverflowError("native battle range exceeded")
    if result == 1:
        return "ally_victory", completed
    if result == 2:
        return "enemy_victory", completed
    return "turn_limit", completed


def format_plain_snapshot(raw, specs, int cycle, int dawn_count):
    """Encode an effect-free native snapshot using the public state schema."""
    from balance_parameters import RUNE_TUNING
    outcome, completed, elapsed_n, elapsed_d, sp, field_turns, shade_turns, records = raw
    cdef size_t i
    cdef dict units = {}
    cdef object spec
    for i in range(len(specs)):
        spec = specs[i]
        (hp, energy, attack, speed, progress_n, progress_d, removed, charges, tidal,
         hydration, critical, stun, bleed, basic_amp, magical_amp, cooldowns) = records[i]
        rune_sets = {
            name: {"strength": strength,
                   "cooldown": min(RUNE_TUNING[name]["cooldown"], max(0, cooldowns.get(name, 0)))}
            for name, strength in spec.rune_set_strengths
        }
        units[spec.unit_id] = {
            "name": spec.name, "side": spec.side,
            "hp": hp, "max_hp": spec.stats.hp,
            "critical_chance": critical // 4 if critical % 4 == 0 else critical / 4,
            "critical_boost_stacks": 0, "blood_pact_empowered_turns": {},
            "desolated_prison_turns": shade_turns if spec.character == "shade" else 0, "energy": energy,
            "ultimate_cost": spec.ultimate_cost, "attack": ((spec.stats.attack * 125 + 50) // 100 if field_turns and spec.side == "ally" else spec.stats.attack), "speed": speed,
            "attack_boost_percent": 0,
            "fortified_percent": min(50, spec.starting_fortified_percent),
            "bleed_stacks": bleed, "action_progress": f"{progress_n}/{progress_d}",
            "downed": bool(hp == 0 and spec.side == "ally"), "removed": removed,
            "stunned_turns": stun, "enhance_stacks": 0,
            "next_basic_amplification_percent": basic_amp,
            "next_magical_amplification_percent": magical_amp, "rune_sets": rune_sets,
            "follow_up_charges": charges if spec.character == "soul" else 0, "marks": {}, "mark_stacks": {"exposed": 0},
            "exposed_mark_durations": [],
            "physical_defense": spec.stats.physical_defense,
            "magical_defense": spec.stats.magical_defense,
            "shred_sources": [], "vulnerability_percent": 0, "vulnerability_sources": [],
            "meteor_shower_charges": charges if spec.character == "luna" else 0, "shield": 0, "shield_sources": [],
            "taunts": [], "reflect_sources": [], "cosmic_veil_stacks": charges if spec.character == "aurora" else 0,
            "radiant_glow": {}, "prismatic_field_turns": field_turns if spec.character == "aurora" else 0, "tidal_wave_mode": tidal + 1,
            "empowered_hydration_turns": hydration, "slows": [],
        }
    return outcome, completed, {
        "cycle_value": cycle, "elapsed_cycles": f"{elapsed_n}/{elapsed_d}",
        "skill_points": sp, "maximum_skill_points": 5 + 2 * dawn_count,
        "active_actor_id": None, "units": units,
    }
