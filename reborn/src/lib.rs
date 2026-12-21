//! Deterministic, headless Two-Tone simulation prototype.
//! See Documentation/Reborn Rust Prototype.md for supported rules and limitations.

use std::collections::HashMap;
use std::thread;

pub const MAX_UNITS: usize = 8;
pub const MAX_TEAM: usize = 4;
pub const RULES_VERSION: u32 = 1;
pub const RNG_VERSION: u32 = 1;

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Damage {
    Physical,
    Magical,
    Mixed,
    True,
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Shape {
    Single,
    Blast,
    Aoe,
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct Strike {
    pub damage: Damage,
    pub shape: Shape,
    pub quarters: u8,
    pub distributed: bool,
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Ability {
    Strike(Strike),
    HealTeam(u16),
    ShieldTeam(u16),
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct UnitSpec {
    pub hp: i32,
    pub attack: i32,
    pub physical_defense: i32,
    pub magical_defense: i32,
    pub speed: u16,
    /// Percent in quarter points. 40 means 10%.
    pub crit_quarters: u16,
    pub basic: Ability,
    pub skill: Ability,
    pub ultimate: Ability,
    pub ultimate_cost: u16,
    /// One reaction per other allied attack, consuming one charge.
    pub follow_up: Option<Strike>,
    pub follow_up_charges: u8,
}

#[derive(Clone, Debug, Hash, PartialEq, Eq)]
pub struct Prepared {
    units: Vec<UnitSpec>,
    split: usize,
    turn_limit: u32,
    rules_version: u32,
    rng_version: u32,
}

impl Prepared {
    pub fn new(
        allies: &[UnitSpec],
        enemies: &[UnitSpec],
        turn_limit: u32,
    ) -> Result<Self, &'static str> {
        if allies.is_empty()
            || enemies.is_empty()
            || allies.len() > MAX_TEAM
            || enemies.len() > MAX_TEAM
        {
            return Err("each team must contain 1 to 4 units");
        }
        if turn_limit == 0 {
            return Err("turn limit must be positive");
        }
        for u in allies.iter().chain(enemies) {
            if !(1..=1_000_000).contains(&u.hp)
                || !(0..=1_000_000).contains(&u.attack)
                || !(-1_000_000..=1_000_000).contains(&u.physical_defense)
                || !(-1_000_000..=1_000_000).contains(&u.magical_defense)
                || u.speed == 0
                || u.crit_quarters > 400
                || u.ultimate_cost == 0
            {
                return Err("invalid unit stats");
            }
            for a in [u.basic, u.skill, u.ultimate] {
                if matches!(a, Ability::Strike(s) if s.quarters == 0) {
                    return Err("strike multiplier must be positive");
                }
            }
            if matches!(u.follow_up, Some(s) if s.quarters == 0) {
                return Err("follow-up multiplier must be positive");
            }
        }
        Ok(Self {
            units: allies.iter().chain(enemies).copied().collect(),
            split: allies.len(),
            turn_limit,
            rules_version: RULES_VERSION,
            rng_version: RNG_VERSION,
        })
    }

    fn side(&self, i: usize) -> usize {
        usize::from(i >= self.split)
    }
    fn range(&self, side: usize) -> std::ops::Range<usize> {
        if side == 0 {
            0..self.split
        } else {
            self.split..self.units.len()
        }
    }
}

// SplitMix64. All arithmetic is explicitly wrapping. Bounded draws use rejection.
#[derive(Clone, Copy)]
struct Random(u64);
impl Random {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: u64) -> u64 {
        let threshold = n.wrapping_neg() % n;
        loop {
            let x = self.next();
            if x >= threshold {
                return x % n;
            }
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Unit {
    hp: i64,
    shield: i64,
    energy: u32,
    turns: u32,
    charges: u8,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    AllyWin,
    EnemyWin,
    Limit,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ResultData {
    pub outcome: Outcome,
    pub turns: u32,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Turn(usize),
    Ultimate(usize),
    Damage {
        source: usize,
        target: usize,
        hp_lost: i64,
        absorbed: i64,
    },
    Heal {
        target: usize,
        amount: i64,
    },
    Shield {
        target: usize,
        amount: i64,
    },
    FollowUp(usize),
}
fn emit(trace: &mut Option<&mut Vec<Event>>, event: Event) {
    if let Some(events) = trace.as_mut() {
        events.push(event);
    }
}
// Positive integer nearest rounding, halves upward.
fn rounded(n: i64, d: i64) -> i64 {
    (n + d / 2) / d
}

fn defended(raw: i64, attack: i64, target: UnitSpec, damage: Damage) -> i64 {
    if attack == 0 {
        return 0;
    }
    if damage == Damage::True {
        return raw;
    }
    let defense_twice = match damage {
        Damage::Physical => 2 * i64::from(target.physical_defense),
        Damage::Magical => 2 * i64::from(target.magical_defense),
        Damage::Mixed => i64::from(target.physical_defense) + i64::from(target.magical_defense),
        Damage::True => unreachable!(),
    };
    rounded(raw * (2 * attack - defense_twice).max(0), 2 * attack)
}

struct Battle<'a, 't> {
    prep: &'a Prepared,
    units: [Unit; MAX_UNITS],
    sp: [u32; 2],
    rng: Random,
    trace: Option<&'t mut Vec<Event>>,
}
impl<'a, 't> Battle<'a, 't> {
    fn new(prep: &'a Prepared, seed: u64, trace: Option<&'t mut Vec<Event>>) -> Self {
        let mut units = [Unit::default(); MAX_UNITS];
        for (i, spec) in prep.units.iter().enumerate() {
            units[i] = Unit {
                hp: i64::from(spec.hp),
                energy: if i < prep.split {
                    rounded(i64::from(spec.ultimate_cost) * 40, 100) as u32
                } else {
                    0
                },
                charges: spec.follow_up_charges,
                ..Unit::default()
            };
        }
        Self {
            prep,
            units,
            sp: [3, 3],
            rng: Random(seed),
            trace,
        }
    }
    fn alive(&self, side: usize) -> bool {
        self.prep.range(side).any(|i| self.units[i].hp > 0)
    }
    fn next_turn(&self) -> usize {
        // With fixed speeds, readiness is (turns taken + 1) / speed.
        // Cross multiplication preserves exact ordering. Formation index breaks ties.
        self.prep
            .units
            .iter()
            .enumerate()
            .filter(|(i, _)| self.units[*i].hp > 0)
            .min_by(|(a, sa), (b, sb)| {
                let left = (u64::from(self.units[*a].turns) + 1) * u64::from(sb.speed);
                let right = (u64::from(self.units[*b].turns) + 1) * u64::from(sa.speed);
                left.cmp(&right).then(a.cmp(b))
            })
            .map(|(i, _)| i)
            .expect("both sides alive")
    }
    fn strike(&mut self, actor: usize, strike: Strike) -> bool {
        let side = self.prep.side(actor);
        let range = self.prep.range(1 - side);
        let mut living = [0usize; MAX_TEAM];
        let mut count = 0;
        for i in range.clone() {
            if self.units[i].hp > 0 {
                living[count] = i;
                count += 1;
            }
        }
        if count == 0 {
            return false;
        }
        let mut targets = [0usize; MAX_TEAM];
        let mut n = 0;
        match strike.shape {
            Shape::Single => {
                targets[0] = living[self.rng.below(count as u64) as usize];
                n = 1;
            }
            Shape::Blast => {
                let primary = living[self.rng.below(count as u64) as usize];
                for i in range {
                    if i.abs_diff(primary) <= 1 && self.units[i].hp > 0 {
                        targets[n] = i;
                        n += 1;
                    }
                }
            }
            Shape::Aoe => {
                targets[..count].copy_from_slice(&living[..count]);
                n = count;
            }
        }
        let spec = self.prep.units[actor];
        let attack = i64::from(spec.attack);
        let total = rounded(attack * i64::from(strike.quarters), 4);
        let mut hit = false;
        for (position, &target) in targets[..n].iter().enumerate() {
            let raw = if strike.distributed && n > 1 {
                total / n as i64 + i64::from((position as i64) < total % n as i64)
            } else {
                total
            };
            let mut damage = defended(raw, attack, self.prep.units[target], strike.damage);
            if damage > 0
                && spec.crit_quarters > 0
                && self.rng.below(400) < u64::from(spec.crit_quarters)
            {
                damage = rounded(damage * 3, 2);
            }
            let absorbed = self.units[target].shield.min(damage);
            self.units[target].shield -= absorbed;
            let lost = self.units[target].hp.min(damage - absorbed);
            self.units[target].hp -= lost;
            // A hit grants ally energy even when shield or defense absorbs all damage.
            if target < self.prep.split {
                self.units[target].energy = (self.units[target].energy + 5)
                    .min(u32::from(self.prep.units[target].ultimate_cost));
            }
            emit(
                &mut self.trace,
                Event::Damage {
                    source: actor,
                    target,
                    hp_lost: lost,
                    absorbed,
                },
            );
            hit = true;
        }
        hit
    }
    fn ability(&mut self, actor: usize, ability: Ability, can_react: bool) {
        let side = self.prep.side(actor);
        match ability {
            Ability::Strike(strike) => {
                if self.strike(actor, strike) && can_react {
                    for ally in self.prep.range(side) {
                        if ally == actor
                            || self.units[ally].hp <= 0
                            || self.units[ally].charges == 0
                        {
                            continue;
                        }
                        if let Some(follow) = self.prep.units[ally].follow_up {
                            if !self.alive(1 - side) {
                                break;
                            }
                            self.units[ally].charges -= 1;
                            emit(&mut self.trace, Event::FollowUp(ally));
                            self.strike(ally, follow);
                        }
                    }
                }
            }
            Ability::HealTeam(percent) => {
                let amount = rounded(
                    i64::from(self.prep.units[actor].hp) * i64::from(percent),
                    100,
                );
                for i in self.prep.range(side) {
                    if self.units[i].hp <= 0 {
                        continue;
                    }
                    let applied =
                        amount.min((i64::from(self.prep.units[i].hp) - self.units[i].hp).max(0));
                    self.units[i].hp += applied;
                    emit(
                        &mut self.trace,
                        Event::Heal {
                            target: i,
                            amount: applied,
                        },
                    );
                }
            }
            Ability::ShieldTeam(percent) => {
                let amount = rounded(
                    i64::from(self.prep.units[actor].hp) * i64::from(percent),
                    100,
                );
                for i in self.prep.range(side) {
                    if self.units[i].hp > 0 {
                        self.units[i].shield = self.units[i].shield.saturating_add(amount);
                        emit(&mut self.trace, Event::Shield { target: i, amount });
                    }
                }
            }
        }
    }
    fn ultimates(&mut self) {
        for i in 0..self.prep.units.len() {
            if self.units[i].hp <= 0 || !self.alive(0) || !self.alive(1) {
                continue;
            }
            let spec = self.prep.units[i];
            if self.units[i].energy >= u32::from(spec.ultimate_cost) {
                self.units[i].energy -= u32::from(spec.ultimate_cost);
                self.units[i].charges = spec.follow_up_charges;
                emit(&mut self.trace, Event::Ultimate(i));
                self.ability(i, spec.ultimate, true);
            }
        }
    }
    fn run(mut self) -> ResultData {
        let mut turns = 0;
        while self.alive(0) && self.alive(1) && turns < self.prep.turn_limit {
            self.ultimates();
            if !self.alive(0) || !self.alive(1) {
                break;
            }
            let actor = self.next_turn();
            self.units[actor].turns += 1;
            turns += 1;
            emit(&mut self.trace, Event::Turn(actor));
            let side = self.prep.side(actor);
            let spec = self.prep.units[actor];
            let (ability, energy) = if self.sp[side] > 0 {
                self.sp[side] -= 1;
                (spec.skill, 20)
            } else {
                self.sp[side] = (self.sp[side] + 1).min(5);
                (spec.basic, 10)
            };
            self.ability(actor, ability, true);
            self.units[actor].energy =
                (self.units[actor].energy + energy).min(u32::from(spec.ultimate_cost));
        }
        let outcome = if !self.alive(1) {
            Outcome::AllyWin
        } else if !self.alive(0) {
            Outcome::EnemyWin
        } else {
            Outcome::Limit
        };
        ResultData { outcome, turns }
    }
}

pub fn simulate(prep: &Prepared, seed: u64) -> ResultData {
    Battle::new(prep, seed, None).run()
}
pub fn trace_battle(prep: &Prepared, seed: u64) -> (ResultData, Vec<Event>) {
    let mut trace = Vec::new();
    let result = Battle::new(prep, seed, Some(&mut trace)).run();
    (result, trace)
}

/// Ordered results, independent seeds, no shared mutable combat state.
pub fn simulate_parallel(prep: &Prepared, seeds: &[u64], workers: usize) -> Vec<ResultData> {
    if seeds.is_empty() {
        return Vec::new();
    }
    let workers = workers.max(1).min(seeds.len());
    if workers == 1 {
        return seeds.iter().map(|&seed| simulate(prep, seed)).collect();
    }
    let chunk = seeds.len().div_ceil(workers);
    thread::scope(|scope| {
        let handles: Vec<_> = seeds
            .chunks(chunk)
            .map(|part| {
                scope.spawn(move || {
                    part.iter()
                        .map(|&seed| simulate(prep, seed))
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        handles
            .into_iter()
            .flat_map(|h| h.join().expect("simulation worker failed"))
            .collect()
    })
}

/// Bounded in-memory prototype cache. Prepared inputs participate in equality
/// checks. At capacity a request with a miss clears the cache before filling.
pub struct ResultCache {
    results: HashMap<Prepared, HashMap<u64, ResultData>>,
    entries: usize,
    capacity: usize,
}
impl Default for ResultCache {
    fn default() -> Self {
        Self::with_capacity(100_000)
    }
}
#[derive(Default, Debug, PartialEq, Eq)]
pub struct CacheCounts {
    pub reused: usize,
    pub simulated: usize,
}
impl ResultCache {
    pub fn with_capacity(capacity: usize) -> Self {
        Self {
            results: HashMap::new(),
            entries: 0,
            capacity,
        }
    }
    pub fn evaluate(&mut self, prep: &Prepared, seeds: &[u64]) -> (Vec<ResultData>, CacheCounts) {
        if self.entries >= self.capacity
            && seeds.iter().any(|seed| {
                !self
                    .results
                    .get(prep)
                    .is_some_and(|entries| entries.contains_key(seed))
            })
        {
            self.clear();
        }
        if seeds.is_empty() {
            return (Vec::new(), CacheCounts::default());
        }
        if self.capacity == 0 {
            return (
                seeds.iter().map(|&seed| simulate(prep, seed)).collect(),
                CacheCounts {
                    reused: 0,
                    simulated: seeds.len(),
                },
            );
        }
        let entries = self.results.entry(prep.clone()).or_default();
        let mut counts = CacheCounts::default();
        let results = seeds
            .iter()
            .map(|&seed| {
                if let Some(result) = entries.get(&seed) {
                    counts.reused += 1;
                    *result
                } else {
                    let result = simulate(prep, seed);
                    counts.simulated += 1;
                    if self.entries < self.capacity {
                        entries.insert(seed, result);
                        self.entries += 1;
                    }
                    result
                }
            })
            .collect();
        (results, counts)
    }
    pub fn clear(&mut self) {
        self.results.clear();
        self.entries = 0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn target() -> UnitSpec {
        let ability = Ability::HealTeam(0);
        UnitSpec {
            hp: 100,
            attack: 20,
            physical_defense: 4,
            magical_defense: 0,
            speed: 20,
            crit_quarters: 0,
            basic: ability,
            skill: ability,
            ultimate: ability,
            ultimate_cost: 100,
            follow_up: None,
            follow_up_charges: 0,
        }
    }

    #[test]
    fn damage_standard_examples() {
        let t = target();
        assert_eq!(defended(20, 20, t, Damage::Physical), 16);
        assert_eq!(defended(20, 20, t, Damage::Magical), 20);
        assert_eq!(defended(20, 20, t, Damage::Mixed), 18);
        assert_eq!(defended(20, 20, t, Damage::True), 20);
        assert_eq!(
            defended(
                20,
                20,
                UnitSpec {
                    physical_defense: -20,
                    ..t
                },
                Damage::Physical
            ),
            40
        );
        assert_eq!(
            defended(
                20,
                20,
                UnitSpec {
                    physical_defense: 40,
                    ..t
                },
                Damage::Physical
            ),
            0
        );
        assert_eq!(defended(0, 0, t, Damage::Physical), 0);
        assert_eq!(rounded(5, 2), 3);
    }

    #[test]
    fn random_stream_is_versioned() {
        let mut rng = Random(0);
        assert_eq!(rng.next(), 0xe220a8397b1dcdaf);
    }

    #[test]
    fn bounded_cache_and_disabled_cache() {
        let t = target();
        let prep = Prepared::new(&[t], &[t], 10).unwrap();
        let mut cache = ResultCache::with_capacity(2);
        let (results, counts) = cache.evaluate(&prep, &[1, 2, 3]);
        assert_eq!(counts.simulated, 3);
        assert!(cache.entries <= 2);
        assert_eq!(results, simulate_parallel(&prep, &[1, 2, 3], 2));
        let mut disabled = ResultCache::with_capacity(0);
        let (_, counts) = disabled.evaluate(&prep, &[1, 1]);
        assert_eq!(counts.simulated, 2);
        assert_eq!(disabled.entries, 0);
    }
}
