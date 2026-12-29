//! Deterministic, headless Two-Tone simulation prototype.
//! See Documentation/Reborn Rust Prototype.md for supported rules and limitations.

use std::collections::HashMap;
use std::thread;

mod characters;
mod autumn;
mod hunter;
mod corrosion;
mod kinetic;
mod redirect;
mod immunity;
mod zero;
mod enemies;
mod extended;
mod ffi;
mod rating_policy;
mod registry;
mod runes;
mod timing;
mod trace;
mod wide_timing;
pub use characters::Character;
use characters::{CharacterState, HitSet};
pub use enemies::Enemy;
pub use kinetic::Kinetic;
pub use rating_policy::RatingProfile;
pub use registry::{mechanic_definition, MechanicDefinition};
pub use runes::{Rune, RuneSet, RuneStat};
use timing::{Ratio, Timeline};
pub use trace::{
    detailed_trace, summarize_trace, validate_trace, DetailedEvent, Duration, ExactRatio,
    StateChange, TraceSummary, UnitTraceTotals,
};
use wide_timing::WideTimeline;

pub const MAX_ALLIES: usize = 4;
pub const MAX_TEAM: usize = 5;
pub const MAX_UNITS: usize = MAX_ALLIES + MAX_TEAM;
pub const RULES_VERSION: u32 = 74;
pub const RNG_VERSION: u32 = 1;
/// Default damage multiplier for a damaging passive, in quarters.
/// Each passive defines its own trigger and may override this value.
pub const BASE_PASSIVE_MULTIPLIER_QUARTERS: u8 = 2;

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Damage {
    Physical,
    Magical,
    Mixed,
    MixedTrue,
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
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Ability {
    Strike(Strike),
    HealTeam(u16),
    /// Remove all debuffs, DoTs and marks from one living ally, including self.
    Cleanse,
    ShieldTeam(u16),
    /// Quarter-percent points of a turn. 400 means 100% of one turn.
    AdvanceSelf(u16),
    AdvanceAlly(u16),
    DelayEnemy(u16),
    /// Signed quarter-percent points. 400 means +100% Speed.
    SpeedSelf {
        percent_quarters: i16,
        turns: u8,
    },
    SlowEnemy {
        percent_quarters: u16,
        turns: u8,
    },
    StunEnemy(u8),
    /// Prevent new debuffs on the user for this many target turns.
    ImmunitySelf(u8),
    /// Protect other allies with a fraction of incoming damage for owner turns.
    Redirect { turns: u8, percent: u8 },
    /// Store HP damage received for owner turns, then release the configured
    /// percentage using the source's damage type and target shape.
    Kinetic { turns: u8, release_percent: u16, damage: Damage, shape: Shape },
    /// Apply this many Corrosion stacks to one random living enemy.
    Corrosion(u8),
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct UnitSpec {
    pub hp: i32,
    pub attack: i32,
    pub physical_defense: i32,
    pub magical_defense: i32,
    /// Signed, whole-number Speed. Values below -10 are clamped at preparation.
    pub speed: i32,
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

/// Neutral benchmark unit using the shared 600-point baseline.
pub fn reference_unit() -> UnitSpec {
    let strike = |shape, quarters| Ability::Strike(Strike {
        damage: Damage::Mixed, shape, quarters,
    });
    UnitSpec {
        hp: i32::from(RuneStat::Hp.baseline()),
        attack: i32::from(RuneStat::Attack.baseline()),
        physical_defense: i32::from(RuneStat::PhysicalDefense.baseline()),
        magical_defense: i32::from(RuneStat::MagicalDefense.baseline()),
        speed: i32::from(RuneStat::Speed.baseline()),
        crit_quarters: RuneStat::CriticalChance.baseline(),
        basic: strike(Shape::Single, 4),
        skill: strike(Shape::Blast, 6),
        ultimate: strike(Shape::Aoe, 8),
        ultimate_cost: 100,
        follow_up: None,
        follow_up_charges: 0,
    }
}

/// Generic encounter scales in quarters, retaining the same ability kit.
pub fn reference_enemy(scale_quarters: u8) -> Option<UnitSpec> {
    if !matches!(scale_quarters, 4..=8 | 9 | 10 | 12) {
        return None;
    }
    let mut unit = reference_unit();
    let scale = |stat: i32| ((i64::from(stat) * i64::from(scale_quarters) + 2) / 4) as i32;
    unit.hp = scale(unit.hp);
    unit.attack = scale(unit.attack);
    unit.physical_defense = scale(unit.physical_defense);
    unit.magical_defense = scale(unit.magical_defense);
    unit.speed = scale(unit.speed);
    unit.crit_quarters = ((u32::from(unit.crit_quarters) * u32::from(scale_quarters) + 2) / 4) as u16;
    Some(unit)
}

#[derive(Clone, Debug, Hash, PartialEq, Eq)]
pub struct Prepared {
    units: Vec<UnitSpec>,
    split: usize,
    turn_limit: u32,
    rules_version: u32,
    rng_version: u32,
    force_timeline: bool,
    characters: Vec<Character>,
    has_characters: bool,
    hunter_hp_bonus: Vec<i32>,
    /// Permanent percentage modifiers granted at battle start, in quarter points.
    passive_speed: Vec<i32>,
    has_corrosion: bool,
    enemies: Vec<Option<Enemy>>,
    has_enemies: bool,
    runes: Vec<runes::Loadout>,
    has_runes: bool,
    rune_equipped: bool,
    rating_profile: Option<RatingProfile>,
    reference_benchmark: bool,
}

const RATE_UNITS_PER_CYCLE: u32 = 40;

fn scaled_speed(base: i32, modifier: i64) -> i32 {
    let base = i64::from(base);
    let scaled = base * 400 + base.abs() * modifier;
    let rounded = if scaled >= 0 { (scaled + 200) / 400 } else { -((-scaled + 200) / 400) };
    rounded.clamp(-10, i64::from(i32::MAX)) as i32
}

/// A Speed of 20 earns 40 rate units, or one turn, per cycle.
fn speed_rate(speed: i32) -> u32 {
    (i64::from(speed.max(-10)) + 20) as u32
}

impl Prepared {
    pub fn new(
        allies: &[UnitSpec],
        enemies: &[UnitSpec],
        turn_limit: u32,
    ) -> Result<Self, &'static str> {
        if allies.is_empty()
            || enemies.is_empty()
            || allies.len() > MAX_ALLIES
            || enemies.len() > MAX_TEAM
        {
            return Err("allies must contain 1 to 4 units and enemies 1 to 5");
        }
        if turn_limit == 0 {
            return Err("turn limit must be positive");
        }
        for u in allies.iter().chain(enemies) {
            if !(1..=1_000_000).contains(&u.hp)
                || !(0..=1_000_000).contains(&u.attack)
                || !(-1_000_000..=1_000_000).contains(&u.physical_defense)
                || !(-1_000_000..=1_000_000).contains(&u.magical_defense)
                || u.crit_quarters > 400
                || u.ultimate_cost == 0
            {
                return Err("invalid unit stats");
            }
            for a in [u.basic, u.skill, u.ultimate] {
                if matches!(a, Ability::Redirect { percent, .. } if percent > 100) {
                    return Err("redirect percentage must be at most 100");
                }
                if matches!(a, Ability::Strike(s) if s.quarters == 0) {
                    return Err("strike multiplier must be positive");
                }
                if matches!(
                    a,
                    Ability::AdvanceSelf(0)
                        | Ability::AdvanceAlly(0)
                        | Ability::DelayEnemy(0)
                        | Ability::StunEnemy(0)
                        | Ability::ImmunitySelf(0)
                        | Ability::Corrosion(0)
                    | Ability::Kinetic { turns: 0, .. }
                    | Ability::Redirect { turns: 0, .. }
                        | Ability::SpeedSelf { turns: 0, .. }
                        | Ability::SlowEnemy { turns: 0, .. }
                ) {
                    return Err("turn effects require positive duration or progress");
                }
            }
            if matches!(u.follow_up, Some(s) if s.quarters == 0) {
                return Err("follow-up multiplier must be positive");
            }
        }
        Ok(Self {
            units: allies.iter().chain(enemies).copied().map(|mut u| {
                u.speed = u.speed.max(-10);
                u
            }).collect(),
            split: allies.len(),
            turn_limit,
            rules_version: RULES_VERSION,
            rng_version: RNG_VERSION,
            force_timeline: false,
            characters: vec![Character::Generic; allies.len() + enemies.len()],
            has_characters: false,
            hunter_hp_bonus: vec![0; allies.len() + enemies.len()],
            passive_speed: vec![0; allies.len() + enemies.len()],
            has_corrosion: allies.iter().chain(enemies).any(|u| [u.basic, u.skill, u.ultimate].iter().any(|a| matches!(a, Ability::Corrosion(_)))),
            enemies: vec![None; allies.len() + enemies.len()],
            has_enemies: false,
            runes: vec![runes::Loadout::default(); allies.len() + enemies.len()],
            has_runes: false,
            rune_equipped: false,
            rating_profile: None,
            reference_benchmark: false,
        })
    }

    /// Scheduler rate in units of 1/40 turn per fixed cycle.
    fn rate(&self, i: usize) -> u32 {
        speed_rate(scaled_speed(self.units[i].speed, i64::from(self.passive_speed[i])))
    }

    /// Prepare a Phase 1 enemy formation, including its kit behavior.
    pub fn against_enemies(
        allies: &[UnitSpec],
        enemies: &[Enemy],
        turn_limit: u32,
    ) -> Result<Self, &'static str> {
        let specs: Vec<_> = enemies.iter().map(|e| e.spec()).collect();
        let mut prep = Self::new(allies, &specs, turn_limit)?;
        for (i, &enemy) in enemies.iter().enumerate() {
            prep.enemies[prep.split + i] = Some(enemy);
        }
        prep.has_enemies = true;
        Ok(prep)
    }

    /// Attach kit behavior to the prepared unit stats, in ally then enemy order.
    /// Each named kit may appear once per side until per-source status storage is expanded.
    pub fn with_characters(mut self, characters: &[Character]) -> Result<Self, &'static str> {
        if self.has_characters {
            return Err("character kits must be supplied once");
        }
        if characters.len() != self.units.len() {
            return Err("one character identifier is required per unit");
        }
        if self.rating_profile.is_some()
            && (characters[..self.split].contains(&Character::Generic)
                || characters[self.split..]
                    .iter()
                    .any(|&c| c != Character::Generic))
        {
            return Err("rating profiles require named allies and non-character enemies");
        }
        for side in [0, 1] {
            let roster = &characters[self.range(side)];
            for character in [
                Character::Soul,
                Character::Dawn,
                Character::Dylan,
                Character::Luna,
                Character::Logan,
                Character::Lily,
                Character::Tsunade,
                Character::Angel,
                Character::Aurora,
                Character::Shade,
                Character::Zero,
                Character::Autumn,
                Character::Hunter,
            ] {
                if roster.iter().filter(|&&c| c == character).count() > 1 {
                    return Err("named characters must be unique on each side");
                }
            }
        }
        if characters
            .iter()
            .zip(&self.enemies)
            .any(|(&character, enemy)| character != Character::Generic && enemy.is_some())
        {
            return Err("enemy kits cannot also have a character kit");
        }
        self.has_characters = characters.iter().any(|&c| c != Character::Generic);
        self.has_corrosion |= characters.contains(&Character::Zero);
        self.characters = characters.to_vec();
        for (i, &character) in characters.iter().enumerate() {
            if character == Character::Hunter {
                let bonus = rounded(i64::from(self.units[i].hp) * 25, 100) as i32;
                self.units[i].hp = self.units[i].hp.checked_add(bonus).ok_or("Hunter HP overflow")?;
                if self.units[i].hp > 1_000_000 { return Err("Hunter HP exceeds supported limits"); }
                self.hunter_hp_bonus[i] = bonus;
            }
        }
        self.passive_speed.fill(0);
        Ok(self)
    }

    /// Diagnostic mode for measuring the exact scheduler on identical inputs.
    pub fn with_exact_timeline(mut self) -> Self {
        self.force_timeline = true;
        self
    }

    /// Enable one of the three weighted profiles for rating battles.
    /// The opposing side must use enemy kits or generic units.
    pub fn with_rating_profile(mut self, profile: RatingProfile) -> Result<Self, &'static str> {
        if self.characters[self.split..]
            .iter()
            .any(|&c| c != Character::Generic)
            || self.characters[..self.split].contains(&Character::Generic)
        {
            return Err("rating profiles require named allies and non-character enemies");
        }
        self.rating_profile = Some(profile);
        Ok(self)
    }

    /// Use standardized generic units and policy-driven actions for discovery.
    pub fn with_reference_benchmark(mut self, profile: RatingProfile) -> Result<Self, &'static str> {
        if self.characters[self.split..].iter().any(|&c| c != Character::Generic)
            || self.enemies.iter().any(Option::is_some)
        {
            return Err("reference benchmarks require generic enemies");
        }
        self.rating_profile = Some(profile);
        self.reference_benchmark = true;
        Ok(self)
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
#[cfg(test)]
thread_local! {
    static TEST_ROLL: std::cell::Cell<Option<u64>> = const { std::cell::Cell::new(None) };
}
impl Random {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: u64) -> u64 {
        #[cfg(test)]
        if let Some(roll) = TEST_ROLL.with(std::cell::Cell::get) {
            return roll % n;
        }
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
    stunned: u8,
    stun_source: Option<usize>,
    immunity: u8,
    immunity_applied_on_turn: u32,
}
#[derive(Clone, Copy, Debug)]
struct SpeedEffect {
    source: usize,
    target: usize,
    percent_quarters: i32,
    remaining: u8,
    applied_on_turn: u32,
    trace_token: u64,
    duration: u8,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    AllyWin,
    EnemyWin,
    Limit,
    Stalled,
    TimingError,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ResultData {
    pub outcome: Outcome,
    pub turns: u32,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DamageBasis {
    pub source_amount: i64,
    pub percent_quarters: u32,
    pub pool: i64,
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Event {
    TurnTiming {
        rotation: (u32, u32),
        progress: (String, String),
    },
    ActionStarted {
        source: usize,
        mechanic: &'static str,
    },
    ActionFinished,
    ResourceChanged {
        source: usize,
        target: usize,
        resource: &'static str,
        before: i64,
        after: i64,
    },
    StatusChanged {
        source: usize,
        target: usize,
        mechanic: &'static str,
        before: i64,
        after: i64,
        remaining: u32,
        transition: &'static str,
    },
    TimedStatus {
        actor: usize,
        source: usize,
        target: usize,
        mechanic: &'static str,
        parent: Option<&'static str>,
        tag: &'static str,
        transition: &'static str,
        before: i64,
        after: i64,
        remaining: u32,
        tick_at: &'static str,
    },
    StackStatus {
        token: u64,
        actor: usize,
        source: usize,
        target: usize,
        mechanic: &'static str,
        tag: &'static str,
        transition: &'static str,
        before: i64,
        after: i64,
        remaining: u32,
        value: u32,
        tick_at: &'static str,
    },
    HitResolved {
        source: usize,
        target: usize,
        damage: Damage,
        shape: Shape,
        quarters: u32,
        calculated: i64,
        after_defense: i64,
        vulnerability: i64,
        final_damage: i64,
        lost: i64,
        absorbed: i64,
        critical: bool,
        hp_before: i64,
        attack: i64,
        amplification: u32,
        critical_multiplier_percent: u32,
    },
    BattleStarted,
    BattleFinished {
        outcome: Outcome,
        turns: u32,
    },
    CycleStarted(u64),
    CycleEnded(u64),
    Turn(usize),
    TurnSkipped(usize),
    TurnEnded(usize),
    StunTick {
        source: usize,
        target: usize,
        remaining: u8,
    },
    StunRemoved {
        source: usize,
        target: usize,
    },
    StunApplied {
        source: usize,
        target: usize,
        turns: u8,
    },
    ProgressAdjusted {
        target: usize,
        quarters: i32,
        before: Option<(String, String)>,
        after: Option<(String, String)>,
    },
    SpeedChanged {
        target: usize,
        speed: i32,
    },
    Ultimate(usize),
    Damage {
        source: usize,
        target: usize,
        hp_lost: i64,
        absorbed: i64,
    },
    Heal {
        source: usize,
        target: usize,
        requested: i64,
        amount: i64,
        before: i64,
    },
    Shield {
        target: usize,
        amount: i64,
    },
    ShieldChanged {
        source: usize,
        target: usize,
        before: i64,
        after: i64,
    },
    Knockout {
        source: usize,
        target: usize,
        hp_before: i64,
    },
    FollowUp(usize),
    CharacterEffect {
        source: usize,
        target: usize,
        effect: &'static str,
        value: i64,
    },
    DerivedDamage {
        source: usize,
        target: usize,
        effect: &'static str,
        hp_lost: i64,
        hp_before: i64,
        final_damage: i64,
        absorbed: i64,
        basis: Option<DamageBasis>,
        critical: bool,
    },
}
#[inline(always)]
fn emit(trace: &mut Option<&mut Vec<Event>>, event: Event) {
    if let Some(events) = trace.as_mut() {
        events.push(event);
    }
}
// Positive integer nearest rounding, halves upward.
/// Split a nonnegative pool in formation order, preserving its integer total.
fn damage_share(pool: i64, position: usize, count: usize) -> i64 {
    debug_assert!(count > 0 && position < count);
    pool / count as i64 + i64::from((position as i64) < pool % count as i64)
}

fn rounded(n: i64, d: i64) -> i64 {
    (n + d / 2) / d
}

#[derive(Clone, Copy)]
struct Defenses {
    physical_defense: i32,
    magical_defense: i32,
}

impl From<UnitSpec> for Defenses {
    #[inline]
    fn from(spec: UnitSpec) -> Self {
        Self {
            physical_defense: spec.physical_defense,
            magical_defense: spec.magical_defense,
        }
    }
}

#[inline]
fn defended(raw: i64, attack: i64, target: impl Into<Defenses>, damage: Damage) -> i64 {
    if attack == 0 {
        return raw;
    }
    if damage == Damage::True {
        return raw;
    }
    let target = target.into();
    // A 1.0x hit cancels the Attack factor in the defense fraction.
    // This avoids a variable-width division for the common Basic Attack.
    if raw == attack {
        return match damage {
            Damage::Physical => (attack - i64::from(target.physical_defense)).max(0),
            Damage::Magical => (attack - i64::from(target.magical_defense)).max(0),
            Damage::Mixed => rounded(
                (2 * attack - i64::from(target.physical_defense)
                    - i64::from(target.magical_defense)).max(0), 2),
            Damage::MixedTrue => rounded(
                (2 * attack - i64::from(target.physical_defense)
                    - i64::from(target.magical_defense)).max(0) + 2 * attack, 4),
            Damage::True => raw,
        };
    }
    if damage == Damage::MixedTrue {
        let defense_twice = i64::from(target.physical_defense) + i64::from(target.magical_defense);
        return rounded(
            raw * ((2 * attack - defense_twice).max(0) + 2 * attack),
            4 * attack,
        );
    }
    let defense_twice = match damage {
        Damage::Physical => 2 * i64::from(target.physical_defense),
        Damage::Magical => 2 * i64::from(target.magical_defense),
        Damage::Mixed => i64::from(target.physical_defense) + i64::from(target.magical_defense),
        Damage::True | Damage::MixedTrue => unreachable!(),
    };
    rounded(raw * (2 * attack - defense_twice).max(0), 2 * attack)
}

// Penetration from Sharp Claws scales Defense as a rational value. Keep
// that fraction until damage is rounded, as in the reference engine.
#[inline]
fn defended_ignoring(raw: i64, attack: i64, target: impl Into<Defenses>, damage: Damage, ignore: i64) -> i64 {
    if ignore == 0 || attack == 0 || damage == Damage::True {
        return defended(raw, attack, target, damage);
    }
    let target = target.into();
    let twice = match damage {
        Damage::Physical => 2 * i64::from(target.physical_defense),
        Damage::Magical => 2 * i64::from(target.magical_defense),
        Damage::Mixed | Damage::MixedTrue => {
            i64::from(target.physical_defense) + i64::from(target.magical_defense)
        }
        Damage::True => unreachable!(),
    };
    let denominator = 200 * attack;
    let remaining = (denominator - twice * (100 - ignore)).max(0);
    if damage == Damage::MixedTrue {
        rounded(raw * (remaining + denominator), 2 * denominator)
    } else {
        rounded(raw * remaining, denominator)
    }
}

struct Battle<'a, 't> {
    prep: &'a Prepared,
    units: [Unit; MAX_UNITS],
    sp: [u32; 2],
    rng: Random,
    action_rng: Random,
    target_rng: Random,
    tie_rng: Random,
    trace: Option<&'t mut Vec<Event>>,
    trace_status_serial: u64,
    trace_tokens: Option<Box<trace::TraceTokens>>,
    cycle: u64,
    last_actor: Option<usize>,
    timeline: Option<Timeline>,
    wide_timeline: Option<WideTimeline>,
    wide_mode: bool,
    speed_effects: Vec<SpeedEffect>,
    timing_error: bool,
    stalled: bool,
    character_state: [CharacterState; MAX_UNITS],
    sp_cap: [u32; 2],
    shreds: Vec<extended::Shred>,
    corrosion: Option<Box<corrosion::CorrosionState>>,
    kinetic: Option<Box<[Option<kinetic::Active>; MAX_UNITS]>>,
    redirect: Option<Box<[Option<redirect::Active>; MAX_UNITS]>>,
    opportunity: u32,
    enemy_state: Option<Box<enemies::EnemyState>>,
    rune_state: Option<Box<runes::RuneState>>,
}
impl<'a, 't> Battle<'a, 't> {
    fn new(prep: &'a Prepared, seed: u64, trace: Option<&'t mut Vec<Event>>) -> Self {
        Self::new_with_mode(prep, seed, trace, false)
    }
    fn new_with_mode(
        prep: &'a Prepared,
        seed: u64,
        trace: Option<&'t mut Vec<Event>>,
        wide_mode: bool,
    ) -> Self {
        let mut units = [Unit::default(); MAX_UNITS];
        for (i, spec) in prep.units.iter().enumerate() {
            units[i] = Unit {
                hp: i64::from(spec.hp),
                energy: if i < prep.split || prep.characters[i] != Character::Generic || prep.reference_benchmark {
                    let starting_percent = 40;
                    rounded(i64::from(spec.ultimate_cost) * starting_percent, 100) as u32
                } else {
                    0
                },
                charges: spec.follow_up_charges,
                ..Unit::default()
            };
        }
        let trace_tokens = trace.as_ref().map(|_| Box::<trace::TraceTokens>::default());
        let mut battle = Self {
            prep,
            units,
            sp: [3, 3],
            rng: Random(seed),
            action_rng: Random(seed.wrapping_add(1_000_003)),
            target_rng: Random(seed.wrapping_add(2_000_033)),
            tie_rng: Random(seed.wrapping_add(3_000_091)),
            trace,
            trace_status_serial: 0,
            trace_tokens,
            cycle: 1,
            last_actor: None,
            timeline: None,
            wide_timeline: None,
            wide_mode,
            speed_effects: Vec::new(),
            timing_error: false,
            stalled: false,
            character_state: [CharacterState::default(); MAX_UNITS],
            sp_cap: [5, 5],
            shreds: Vec::new(),
            corrosion: prep.has_corrosion.then(|| Box::new(corrosion::CorrosionState::default())),
            redirect: prep.units.iter().any(|u| [u.basic, u.skill, u.ultimate].iter()
                .any(|a| matches!(a, Ability::Redirect { .. })))
                .then(|| Box::new([None; MAX_UNITS])),
            kinetic: prep.units.iter().any(|u| [u.basic, u.skill, u.ultimate].iter()
                .any(|a| matches!(a, Ability::Kinetic { .. })))
                .then(|| Box::new([None; MAX_UNITS])),
            opportunity: 0,
            enemy_state: (prep.has_enemies || prep.characters.contains(&Character::Logan))
                .then(|| Box::new(enemies::EnemyState::default())),
            rune_state: prep
                .has_runes
                .then(|| Box::new(runes::RuneState::default())),
        };
        for side in [0, 1] {
            if prep
                .range(side)
                .any(|i| prep.characters[i] == Character::Dawn)
            {
                battle.sp[side] += 2;
                battle.sp_cap[side] += 2;
            }
        }
        if prep.force_timeline {
            if wide_mode {
                battle.ensure_wide_timeline();
            } else if battle.ensure_timeline().is_none() {
                battle.timing_error = true;
            }
        }
        emit(&mut battle.trace, Event::BattleStarted);
        emit(&mut battle.trace, Event::CycleStarted(1));
        if battle.trace.is_some() {
            for i in 0..prep.units.len() {
                let charges = battle.units[i].charges;
                if charges > 0 {
                    battle.units[i].charges = 0;
                    let mechanic = if prep.characters[i] == Character::Soul {
                        "soul.follow_up_charges"
                    } else {
                        "combat.follow_up_charges"
                    };
                    battle.status_grant(i, i, mechanic, |b| b.units[i].charges = charges);
                }
            }
        }
        if prep.has_characters {
            battle.extended_init();
        }
        battle
    }

    fn alive(&self, side: usize) -> bool {
        self.prep.range(side).any(|i| self.units[i].hp > 0)
    }
    fn ensure_wide_timeline(&mut self) {
        if self.wide_timeline.is_some() {
            return;
        }
        let (n, d) = self
            .last_actor
            .map_or((0, 1), |i| (self.units[i].turns, self.prep.rate(i)));
        let mut speeds = [0u32; MAX_UNITS];
        let mut turns = [0u32; MAX_UNITS];
        for i in 0..self.prep.units.len() {
            speeds[i] = self.prep.rate(i);
            turns[i] = self.units[i].turns;
        }
        self.wide_timeline = Some(WideTimeline::from_turns(
            &speeds[..self.prep.units.len()],
            &turns,
            n,
            d,
        ));
    }
    fn ensure_timeline(&mut self) -> Option<()> {
        if self.timeline.is_some() {
            return Some(());
        }
        let now = if let Some(i) = self.last_actor {
            Ratio::new(
                i128::from(self.units[i].turns),
                i128::from(self.prep.rate(i)),
            )?
        } else {
            Ratio::ZERO
        };
        let mut speeds = [0u32; MAX_UNITS];
        let mut turns = [0u32; MAX_UNITS];
        for i in 0..self.prep.units.len() {
            speeds[i] = self.prep.rate(i);
            turns[i] = self.units[i].turns;
        }
        self.timeline = Some(Timeline::from_turns(
            &speeds[..self.prep.units.len()],
            &turns,
            now,
        )?);
        Some(())
    }
    fn adjust_progress(&mut self, target: usize, quarters: i32) -> Option<()> {
        if quarters < 0 && self.is_immune(target) { return Some(()); }
        if self.wide_mode {
            self.ensure_wide_timeline();
            let before = self.trace_progress(target);
            self.wide_timeline.as_mut()?.adjust(target, quarters);
            let after = self.trace_progress(target);
            emit(
                &mut self.trace,
                Event::ProgressAdjusted {
                    target,
                    quarters,
                    before,
                    after,
                },
            );
            return Some(());
        }
        self.ensure_timeline()?;
        let before = self.trace_progress(target);
        self.timeline.as_mut()?.adjust(target, quarters)?;
        let after = self.trace_progress(target);
        emit(
            &mut self.trace,
            Event::ProgressAdjusted {
                target,
                quarters,
                before,
                after,
            },
        );
        Some(())
    }
    /// Percentage modifiers apply additively to the base stat's magnitude.
    fn current_speed(&self, target: usize) -> i32 {
        let modifier: i64 = self.speed_effects.iter()
            .filter(|e| e.target == target)
            .map(|e| i64::from(e.percent_quarters))
            .sum();
        let (base, bonus) = if self.prep.enemies[target] == Some(Enemy::Tiger) {
            (48, 200)
        } else {
            (self.prep.units[target].speed, 0)
        };
        scaled_speed(base, bonus + modifier + i64::from(self.prep.passive_speed[target]))
    }

    fn update_speed(&mut self, target: usize) -> Option<()> {
        if !self.wide_mode {
            self.ensure_timeline()?;
        }
        let speed = self.current_speed(target);
        let rate = speed_rate(speed);
        if self.wide_mode {
            self.ensure_wide_timeline();
            self.wide_timeline.as_mut()?.change_speed(target, rate);
        } else {
            self.timeline.as_mut()?.change_speed(target, rate)?;
        }
        emit(&mut self.trace, Event::SpeedChanged { target, speed });
        Some(())
    }
    fn speed_effect(
        &mut self,
        source: usize,
        target: usize,
        percent_quarters: i32,
        turns: u8,
    ) -> Option<()> {
        if percent_quarters < 0 && self.is_immune(target) { return Some(()); }
        // Reapplying the same source to the same target refreshes its contribution.
        let index = self
            .speed_effects
            .iter()
            .position(|e| e.source == source && e.target == target);
        let previous = index.map(|i| self.speed_effects[i]);
        let same_kind =
            previous.is_some_and(|e| (e.percent_quarters < 0) == (percent_quarters < 0));
        if let Some(old) = previous.filter(|_| !same_kind) {
            self.trace_speed_status(old, "status.removed", old.percent_quarters);
        }
        let token = if same_kind {
            previous.unwrap().trace_token
        } else {
            self.next_trace_status_token()
        };
        let effect = SpeedEffect {
            source,
            target,
            percent_quarters,
            remaining: turns,
            applied_on_turn: self.units[target].turns,
            trace_token: token,
            duration: turns,
        };
        if let Some(i) = index {
            self.speed_effects[i] = effect;
        } else {
            self.speed_effects.push(effect);
        }
        self.trace_speed_status(
            effect,
            if same_kind {
                "status.refreshed"
            } else {
                "status.applied"
            },
            if same_kind {
                previous.unwrap().percent_quarters
            } else {
                0
            },
        );
        self.update_speed(target)
    }
    fn finish_turn(&mut self, actor: usize) -> Option<()> {
        self.kinetic_finish(actor);
        self.redirect_finish(actor);
        if self.units[actor].immunity > 0
            && self.units[actor].immunity_applied_on_turn < self.units[actor].turns
        {
            self.status_edit(actor, actor, "status.ticked", None, |b| {
                b.units[actor].immunity -= 1;
            });
        }
        let mut expired = false;
        let turn = self.units[actor].turns;
        if self.trace.is_some() {
            for i in 0..self.speed_effects.len() {
                let e = &mut self.speed_effects[i];
                if e.target == actor && e.applied_on_turn < turn {
                    e.remaining -= 1;
                    let copy = *e;
                    if copy.remaining == 0 {
                        expired = true;
                    }
                    self.trace_speed_status(
                        copy,
                        if copy.remaining == 0 {
                            "status.expired"
                        } else {
                            "status.ticked"
                        },
                        copy.percent_quarters,
                    );
                }
            }
            self.speed_effects.retain(|e| e.remaining > 0);
            if expired {
                self.update_speed(actor)?;
            }
            return Some(());
        }
        self.speed_effects.retain_mut(|e| {
            if e.target == actor && e.applied_on_turn < turn {
                e.remaining -= 1;
                if e.remaining == 0 {
                    expired = true;
                    return false;
                }
            }
            true
        });
        if expired {
            self.update_speed(actor)?;
        }
        Some(())
    }
    fn random_living(&mut self, side: usize, exclude: Option<usize>) -> Option<usize> {
        let mut candidates = [0usize; MAX_TEAM];
        let mut count = 0;
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 && Some(i) != exclude {
                candidates[count] = i;
                count += 1;
            }
        }
        if count == 0 {
            None
        } else {
            Some(candidates[self.rng.below(count as u64) as usize])
        }
    }
    fn take_turn(&mut self) -> Option<usize> {
        let actor = if let Some(timeline) = self.wide_timeline.as_mut() {
            let alive = self.units.map(|u| u.hp > 0);
            let next = if self.prep.rating_profile.is_some() {
                timeline.take_next_with_ties(&alive, Some(&mut self.tie_rng))
            } else {
                timeline.take_next(&alive)
            };
            match next {
                Some(i) => i,
                None => {
                    self.stalled = true;
                    return None;
                }
            }
        } else if let Some(timeline) = self.timeline.as_mut() {
            let alive = self.units.map(|u| u.hp > 0);
            let next = if self.prep.rating_profile.is_some() {
                timeline.take_next_with_ties(&alive, Some(&mut self.tie_rng))
            } else {
                timeline.take_next(&alive)
            };
            match next? {
                Some(i) => i,
                None => {
                    self.stalled = true;
                    return None;
                }
            }
        } else {
            let first = self.next_turn();
            if self.prep.rating_profile.is_some() {
                let mut ties = [0; MAX_UNITS];
                let mut count = 0;
                for (i, _) in self.prep.units.iter().enumerate() {
                    if self.units[i].hp > 0
                        && (u64::from(self.units[i].turns) + 1)
                            * u64::from(self.prep.rate(first))
                            == (u64::from(self.units[first].turns) + 1) * u64::from(self.prep.rate(i))
                    {
                        ties[count] = i;
                        count += 1;
                    }
                }
                if count > 1 {
                    ties[self.tie_rng.below(count as u64) as usize]
                } else {
                    first
                }
            } else {
                first
            }
        };
        self.record_turn(actor)
    }
    fn record_turn(&mut self, actor: usize) -> Option<usize> {
        if self.trace.is_some() && self.rune_state.is_some() {
            self.status_edit(actor, actor, "status.ticked", None, |b| {
                b.units[actor].turns += 1
            });
        } else {
            self.units[actor].turns += 1;
        }
        self.last_actor = Some(actor);
        if self.trace.is_some() {
            let cycle = if let Some(timeline) = self.wide_timeline.as_ref() {
                timeline.cycle(RATE_UNITS_PER_CYCLE)?
            } else {
                let now = if let Some(timeline) = self.timeline.as_ref() {
                    timeline.now
                } else {
                    Ratio::new(
                        i128::from(self.units[actor].turns),
                        i128::from(self.prep.rate(actor)),
                    )?
                };
                now.cycle(RATE_UNITS_PER_CYCLE)?
            };
            while self.cycle < cycle {
                emit(&mut self.trace, Event::CycleEnded(self.cycle));
                self.cycle += 1;
                emit(&mut self.trace, Event::CycleStarted(self.cycle));
            }
        }
        Some(actor)
    }
    fn next_turn(&self) -> usize {
        // With fixed speeds, readiness is (turns taken + 1) / speed.
        // Cross multiplication preserves exact ordering. Formation index breaks ties.
        self.prep
            .units
            .iter()
            .enumerate()
            .filter(|(i, _)| self.units[*i].hp > 0)
            .min_by(|(a, _), (b, _)| {
                let left = (u64::from(self.units[*a].turns) + 1) * u64::from(self.prep.rate(*b));
                let right = (u64::from(self.units[*b].turns) + 1) * u64::from(self.prep.rate(*a));
                left.cmp(&right).then(a.cmp(b))
            })
            .map(|(i, _)| i)
            .expect("both sides alive")
    }
    fn strike(&mut self, actor: usize, strike: Strike) -> bool {
        !self
            .strike_hits(actor, strike, None, u32::from(strike.quarters), 0, false)
            .is_empty()
    }
    fn strike_hits(
        &mut self,
        actor: usize,
        strike: Strike,
        primary: Option<usize>,
        quarters: u32,
        amplification: u32,
        double_crit: bool,
    ) -> HitSet {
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
            return HitSet::default();
        }
        let taunted = if primary.is_none() && strike.shape != Shape::Aoe {
            self.taunt_target(actor)
        } else {
            None
        };
        let chosen = primary
            .or(taunted)
            .filter(|&i| living[..count].contains(&i))
            .unwrap_or_else(|| {
                if strike.shape == Shape::Aoe {
                    living[0]
                } else {
                    living[self.rng.below(count as u64) as usize]
                }
            });
        let mut targets = [0usize; MAX_TEAM];
        let mut n = 0;
        match strike.shape {
            Shape::Single => {
                targets[0] = chosen;
                n = 1;
            }
            Shape::Blast => {
                let primary = chosen;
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
        self.resolve_targets_with_crit(actor, strike, &targets[..n], quarters, amplification, double_crit)
    }
    fn resolve_targets(
        &mut self,
        actor: usize,
        strike: Strike,
        targets: &[usize],
        quarters: u32,
        amplification: u32,
    ) -> HitSet {
        self.resolve_targets_with_crit(actor, strike, targets, quarters, amplification, false)
    }

    fn resolve_targets_with_crit(
        &mut self,
        actor: usize,
        strike: Strike,
        targets: &[usize],
        quarters: u32,
        amplification: u32,
        double_crit: bool,
    ) -> HitSet {
        let n = targets.len();
        let attack = self.effective_attack(actor);
        let total = rounded(attack * i64::from(quarters), 4);
        let total = rounded(total * (100 + i64::from(amplification)), 100);
        // Reflection resolves after all direct hits in the reference engine.
        let crit = if double_crit {
            self.critical_chance(actor).saturating_mul(2).min(400)
        } else {
            self.critical_chance(actor)
        };
        let mut absorbed_by_target = [0; MAX_TEAM];
        let mut hits = HitSet::default();
        for (position, &target) in targets[..n].iter().enumerate() {
            let raw = if self.prep.characters[actor] == Character::Angel
                && self.character_state[actor].extra.field > 0
                && strike.shape != Shape::Single
            {
                total
            } else {
                damage_share(total, position, n)
            };
            let critical = raw > 0 && crit > 0 && self.rng.below(400) < u64::from(crit);
            let mut damage = if strike.damage == Damage::True {
                if attack == 0 {
                    0
                } else {
                    raw
                }
            } else {
                let defense = self.effective_defense(actor, target);
                let defense_ignore = (if critical { 50 } else { 0 })
                    + if self.prep.enemies[actor] == Some(Enemy::Bear) {
                        25
                    } else {
                        0
                    };
                if defense_ignore > 0 {
                    defended_ignoring(raw, attack, defense, strike.damage, defense_ignore)
                } else {
                    defended(raw, attack, defense, strike.damage)
                }
            };
            let after_defense = damage;
            let vulnerability = self.vulnerability_tenths(target);
            damage = rounded(damage * (1000 + vulnerability), 1000);
            if self.enemy_state.is_some() {
                damage = rounded(damage * (100 - self.enemy_fortified(target)), 100);
            }
            damage = rounded(damage * (100 - self.hunter_fortified(target)), 100);
            if critical {
                damage = self.rune_critical_damage(actor, damage);
            }
            let transfer = self.redirect_split(actor, target, damage);
            if let Some((_, amount)) = transfer { damage -= amount; }
            let absorbed = self.units[target].shield.min(damage);
            let shield_before = self.units[target].shield;
            self.units[target].shield -= absorbed;
            let hp_before = self.units[target].hp;
            let lost = self.units[target].hp.min(damage - absorbed);
            self.units[target].hp -= lost;
            self.kinetic_store(target, lost);
            let critical_multiplier_percent = if critical {
                150 + if self.trace.is_some() {
                    rounded(i64::from(self.critical_damage_bonus(actor)) * 3, 2) as u32
                } else { 0 }
            } else { 100 };
            emit(
                &mut self.trace,
                Event::HitResolved {
                    source: actor,
                    target,
                    damage: strike.damage,
                    shape: strike.shape,
                    quarters,
                    calculated: raw,
                    after_defense,
                    vulnerability,
                    final_damage: damage,
                    lost,
                    absorbed,
                    critical,
                    hp_before,
                    attack,
                    amplification,
                    critical_multiplier_percent,
                },
            );
            self.trace_shield_change(actor, target, shield_before, self.units[target].shield);
            if hp_before > 0 && self.units[target].hp == 0 {
                emit(
                    &mut self.trace,
                    Event::Knockout {
                        source: actor,
                        target,
                            hp_before,
                    },
                );
            }
            // A hit grants ally energy even when defense or shield absorbs all damage.
            if target < self.prep.split || self.prep.characters[target] != Character::Generic {
                self.change_energy(target, 5, actor);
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
            if self.prep.has_characters && self.units[target].hp == 0 {
                self.extended_death(target);
            }
            if let Some((protector, amount)) = transfer {
                self.redirect_transfer(actor, protector, amount);
            }
            hits.push(target, lost, critical);
            hits.landed |= lost + absorbed > 0;
            absorbed_by_target[position] = absorbed;
        }
        if self.rune_state.is_some() {
            for (&target, &absorbed) in targets.iter().zip(&absorbed_by_target) {
                self.rune_reflect(actor, target, absorbed);
            }
        }
        hits
    }
    fn ability(&mut self, actor: usize, ability: Ability, can_react: bool) {
        self.ability_amplified(actor, ability, can_react, 0);
    }
    fn ability_amplified(&mut self, actor: usize, ability: Ability, can_react: bool, amp: u32) {
        let side = self.prep.side(actor);
        match ability {
            Ability::Strike(strike) => {
                let hit = if self.prep.has_characters || self.rune_state.is_some() {
                    !self
                        .character_attack(
                            actor,
                            strike,
                            None,
                            u32::from(strike.quarters),
                            amp,
                            can_react,
                        )
                        .is_empty()
                } else {
                    self.strike(actor, strike)
                };
                if hit && can_react {
                    for ally in self.prep.range(side) {
                        if ally == actor
                            || self.units[ally].hp <= 0
                            || self.units[ally].stunned > 0
                            || self.units[ally].charges == 0
                        {
                            continue;
                        }
                        if let Some(follow) = self.prep.units[ally].follow_up {
                            if !self.alive(1 - side) {
                                break;
                            }
                            self.status_edit(ally, ally, "status.removed", None, |b| {
                                b.units[ally].charges -= 1
                            });
                            emit(&mut self.trace, Event::FollowUp(ally));
                            self.strike(ally, follow);
                        }
                    }
                }
            }
            Ability::AdvanceSelf(q) => {
                if self.adjust_progress(actor, i32::from(q)).is_none() {
                    self.timing_error = true;
                }
            }
            Ability::AdvanceAlly(q) => {
                if let Some(target) = self.random_living(side, Some(actor)) {
                    if self.adjust_progress(target, i32::from(q)).is_none() {
                        self.timing_error = true;
                    }
                    if self.rune_state.is_some() {
                        self.rune_unity(actor);
                    }
                }
            }
            Ability::DelayEnemy(q) => {
                if let Some(target) = self.random_living(1 - side, None) {
                    if self.adjust_progress(target, -i32::from(q)).is_none() {
                        self.timing_error = true;
                    }
                }
            }
            Ability::SpeedSelf {
                percent_quarters,
                turns,
            } => {
                if self
                    .speed_effect(actor, actor, i32::from(percent_quarters), turns)
                    .is_none()
                {
                    self.timing_error = true;
                }
            }
            Ability::SlowEnemy {
                percent_quarters,
                turns,
            } => {
                if let Some(target) = self.random_living(1 - side, None) {
                    if self
                        .speed_effect(actor, target, -i32::from(percent_quarters), turns)
                        .is_none()
                    {
                        self.timing_error = true;
                    }
                }
            }
            Ability::Cleanse => {
                if let Some(target) = self.random_living(side, None) {
                    self.cleanse(actor, target);
                }
            }
            Ability::Redirect { turns, percent } => self.redirect_start(actor, turns, percent),
            Ability::Kinetic { turns, release_percent, damage, shape } => {
                self.kinetic_start(actor, turns, release_percent, damage, shape);
            }
            Ability::Corrosion(stacks) => {
                if let Some(target) = self.random_living(1 - side, None) {
                    self.apply_corrosion(actor, target, stacks);
                }
            }
            Ability::ImmunitySelf(turns) => self.grant_immunity(actor, actor, turns),
            Ability::StunEnemy(turns) => {
                if let Some(target) = self.random_living(1 - side, None) {
                    // An existing stun prevents a second stun from stacking.
                    if self.units[target].stunned == 0 {
                        self.units[target].stunned = turns;
                        self.units[target].stun_source = Some(actor);
                        emit(
                            &mut self.trace,
                            Event::StunApplied {
                                source: actor,
                                target,
                                turns,
                            },
                        );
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
                    self.heal(actor, i, amount);
                }
            }
            Ability::ShieldTeam(percent) => {
                let amount = rounded(
                    i64::from(self.prep.units[actor].hp) * i64::from(percent),
                    100,
                );
                for i in self.prep.range(side) {
                    if self.units[i].hp > 0 {
                        self.gain_shield(actor, i, amount);
                    }
                }
            }
        }
    }
    fn ultimates(&mut self) -> bool {
        let mut used = false;
        for i in 0..self.prep.units.len() {
            if self.timing_error {
                break;
            }
            // Check energy before scanning either side for survivors or
            // checking Dawn's ally requirement. Ultimates can change both.
            if self.units[i].hp <= 0
                || self.prep.enemies[i].is_some()
                || self.units[i].stunned > 0
                || self.units[i].energy < self.energy_cost(i)
                || !self.character_ultimate_available(i)
                || !self.alive(0)
                || !self.alive(1)
            {
                continue;
            }
            let spec = self.prep.units[i];
            let cost = self.energy_cost(i);
            if (self.prep.characters[i] != Character::Generic || self.prep.reference_benchmark)
                && !self.rating_ultimate() {
                continue;
            }
            used = true;
            let mechanic = self.prep.characters[i].action_name("ultimate");
            self.traced_action(i, mechanic, |battle| {
                let before = battle.units[i].energy;
                battle.units[i].energy -= cost;
                let after = battle.units[i].energy;
                emit(
                    &mut battle.trace,
                    Event::ResourceChanged {
                        source: i,
                        target: i,
                        resource: "ultimate_energy",
                        before: i64::from(before),
                        after: i64::from(after),
                    },
                );
                if battle.prep.characters[i] == Character::Generic {
                    battle.status_grant(i, i, "combat.follow_up_charges", |b| {
                        b.units[i].charges = spec.follow_up_charges
                    });
                }
                emit(&mut battle.trace, Event::Ultimate(i));
                if battle.prep.characters[i] == Character::Generic {
                    if battle.prep.reference_benchmark {
                        if let Ability::Strike(strike) = spec.ultimate {
                            let target = battle.rating_target(i, strike.shape);
                            battle.character_attack(i, strike, target, u32::from(strike.quarters), 0, true);
                        }
                    } else {
                        battle.ability(i, spec.ultimate, true);
                    }
                } else {
                    battle.character_ultimate(i);
                }
                if battle.rune_state.is_some() {
                    battle.rune_ultimate(i);
                }
            });
        }
        used
    }
    fn step(&mut self) -> bool {
        let mut planned = None;
        if self.prep.rating_profile.is_some() {
            // The rating runner advances the clock, checks ultimates, then
            // selects among the units still ready at that instant.
            loop {
                let alive = self.units.map(|u| u.hp > 0);
                let ready = if self.wide_mode {
                    self.ensure_wide_timeline();
                    self.wide_timeline
                        .as_mut()
                        .unwrap()
                        .advance_to_ready(&alive)
                } else {
                    let Some(()) = self.ensure_timeline() else {
                        self.timing_error = true;
                        return false;
                    };
                    let Some(plan) = self.timeline.as_mut().unwrap().plan_next(&alive) else {
                        self.timing_error = true;
                        return false;
                    };
                    planned = plan;
                    plan.is_some()
                };
                if !ready {
                    self.stalled = true;
                    return false;
                }
                let used = self.ultimates();
                if !self.alive(0) || !self.alive(1) || self.timing_error {
                    return false;
                }
                if !used && !self.wide_mode {
                    // No combat state changed. Reuse the selected instant and
                    // ties without scanning all clocks a second time.
                    break;
                }
                planned = None;
                let alive = self.units.map(|u| u.hp > 0);
                let ready = if self.wide_mode {
                    self.wide_timeline.as_ref().unwrap().has_ready(&alive)
                } else {
                    let Some(ready) = self.timeline.as_ref().unwrap().has_ready(&alive) else {
                        self.timing_error = true;
                        return false;
                    };
                    ready
                };
                if ready {
                    break;
                }
            }
        } else {
            self.ultimates();
        }
        if !self.alive(0) || !self.alive(1) || self.timing_error {
            return false;
        }
        self.opportunity += 1;
        let actor = if let Some(plan) = planned {
            let next = self
                .timeline
                .as_mut()
                .unwrap()
                .consume_plan(plan, Some(&mut self.tie_rng));
            next.and_then(|i| self.record_turn(i))
        } else {
            self.take_turn()
        };
        let Some(actor) = actor else {
            if !self.stalled {
                self.timing_error = true;
            }
            return false;
        };
        emit(&mut self.trace, Event::Turn(actor));
        if self.trace.is_some() {
            self.emit_turn_timing(actor);
        }
        self.traced_action(actor, "turn.start_effects", |battle| {
            if battle.prep.has_characters {
                battle.character_start_statuses(actor);
            }
            if battle.enemy_state.is_some() {
                battle.enemy_start(actor);
            }
            if battle.prep.has_corrosion && battle.units[actor].hp > 0 {
                battle.tick_corrosion(actor);
            }
            if battle.prep.has_characters && battle.units[actor].hp > 0 {
                battle.extended_start(actor);
            }
        });
        let alive_after_start = self.units[actor].hp > 0;
        if self.units[actor].hp <= 0 {
            emit(&mut self.trace, Event::TurnSkipped(actor));
        } else if self.units[actor].stunned > 0 {
            self.units[actor].stunned -= 1;
            let remaining = self.units[actor].stunned;
            if let Some(source) = self.units[actor].stun_source {
                emit(
                    &mut self.trace,
                    Event::StunTick {
                        source,
                        target: actor,
                        remaining,
                    },
                );
            }
            if remaining == 0 {
                self.units[actor].stun_source = None;
            }
            emit(&mut self.trace, Event::TurnSkipped(actor));
        } else if let Some(enemy) = self.prep.enemies[actor] {
            self.traced_action(actor, "enemy.turn", |battle| {
                battle.enemy_turn(actor, enemy)
            });
        } else if self.prep.characters[actor] != Character::Generic {
            self.character_start_turn(actor);
            if self.units[actor].hp > 0 && self.alive(1 - self.prep.side(actor)) {
                self.traced_action(actor, "character.turn", |battle| {
                    battle.character_turn(actor)
                });
            }
        } else if self.prep.reference_benchmark {
            let side = self.prep.side(actor);
            let spec = self.prep.units[actor];
            let skill = self.rating_skill(actor);
            let ability = if skill {
                self.change_sp(side, -1, actor);
                spec.skill
            } else {
                self.change_sp(side, 1, actor);
                spec.basic
            };
            if skill && self.rune_state.is_some() {
                self.rune_skill_begin(actor);
            }
            if let Ability::Strike(strike) = ability {
                let target = self.rating_target(actor, strike.shape);
                let amp = if !skill && self.rune_state.is_some() {
                    self.rune_basic_amp(actor)
                } else {
                    0
                };
                let hits = self.character_attack(actor, strike, target, u32::from(strike.quarters), amp, true);
                if !skill && self.rune_state.is_some() {
                    self.rune_basic_end(actor, hits);
                }
            }
            self.energy(actor, if skill { 20 } else { 10 });
        } else {
            let side = self.prep.side(actor);
            let spec = self.prep.units[actor];
            let (ability, energy, amp) = if self.sp[side] > 0 {
                self.change_sp(side, -1, actor);
                (spec.skill, 20, 0)
            } else {
                self.change_sp(side, 1, actor);
                let amp = self.character_state[actor].amplification;
                self.status_edit(actor, actor, "status.removed", None, |b| {
                    b.character_state[actor].amplification = 0
                });
                (spec.basic, 10, amp)
            };
            if self.rune_state.is_some() && energy == 20 {
                self.rune_skill_begin(actor);
            }
            let amp = amp
                + if energy == 10 && self.rune_state.is_some() {
                    self.rune_basic_amp(actor)
                } else {
                    0
                };
            if energy == 10 && self.rune_state.is_some() {
                if let Ability::Strike(s) = ability {
                    let hits =
                        self.character_attack(actor, s, None, u32::from(s.quarters), amp, true);
                    self.rune_basic_end(actor, hits);
                } else {
                    self.ability_amplified(actor, ability, true, amp);
                }
            } else {
                self.ability_amplified(actor, ability, true, amp);
            }
            self.energy(actor, energy);
        }
        self.traced_action(actor, "turn.end_effects", |battle| {
            if !alive_after_start {
                return;
            }
            if battle.rune_state.is_some() {
                battle.rune_skill_end(actor);
                battle.rune_finish(actor);
            }
            if battle.prep.has_characters {
                battle.character_finish_turn(actor);
            }
            if battle.prep.has_enemies {
                battle.enemy_finish(actor);
            }
        });
        if self.finish_turn(actor).is_none() {
            self.timing_error = true;
        }
        emit(&mut self.trace, Event::TurnEnded(actor));
        true
    }
    fn run(mut self) -> ResultData {
        let mut turns = 0;
        while self.alive(0) && self.alive(1) && turns < self.prep.turn_limit && !self.timing_error {
            if !self.step() {
                break;
            }
            turns += 1;
        }
        let outcome = if self.timing_error {
            Outcome::TimingError
        } else if self.stalled {
            Outcome::Stalled
        } else if !self.alive(1) {
            Outcome::AllyWin
        } else if !self.alive(0) {
            Outcome::EnemyWin
        } else {
            Outcome::Limit
        };
        // The terminal event is the common source for both ratings and traces.
        let finished = Event::BattleFinished { outcome, turns };
        let result = match finished {
            Event::BattleFinished { outcome, turns } => ResultData { outcome, turns },
            _ => unreachable!(),
        };
        emit(&mut self.trace, finished);
        result
    }
}

pub fn simulate(prep: &Prepared, seed: u64) -> ResultData {
    let result = Battle::new(prep, seed, None).run();
    if result.outcome == Outcome::TimingError {
        Battle::new_with_mode(prep, seed, None, true).run()
    } else {
        result
    }
}
pub fn trace_battle(prep: &Prepared, seed: u64) -> (ResultData, Vec<Event>) {
    let mut trace = Vec::new();
    let result = Battle::new(prep, seed, Some(&mut trace)).run();
    let result = if result.outcome == Outcome::TimingError {
        trace.clear();
        Battle::new_with_mode(prep, seed, Some(&mut trace), true).run()
    } else {
        result
    };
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

    #[test]
    fn shared_damage_preserves_pool_in_formation_order() {
        assert_eq!(damage_share(20, 0, 3), 7);
        assert_eq!(damage_share(20, 1, 3), 7);
        assert_eq!(damage_share(20, 2, 3), 6);
        assert_eq!(damage_share(20, 0, 1), 20);
        assert_eq!(damage_share(1, 2, 3), 0);
    }

    #[test]
    fn reference_units_use_shared_baselines_and_exclude_named_enemies() {
        let unit = reference_unit();
        assert_eq!(
            (unit.hp, unit.attack, unit.physical_defense, unit.magical_defense,
             unit.speed, unit.crit_quarters),
            (80, 20, 5, 5, 20, 40)
        );
        assert!(matches!(unit.basic, Ability::Strike(Strike { shape: Shape::Single, quarters: 4, .. })));
        assert!(matches!(unit.skill, Ability::Strike(Strike { shape: Shape::Blast, quarters: 6, .. })));
        assert!(matches!(unit.ultimate, Ability::Strike(Strike { shape: Shape::Aoe, quarters: 8, .. })));
        for (quarters, expected) in [(4, (80, 20, 5, 5, 20, 40)),
                                     (5, (100, 25, 6, 6, 25, 50)),
                                     (6, (120, 30, 8, 8, 30, 60)),
                                     (7, (140, 35, 9, 9, 35, 70)),
                                     (8, (160, 40, 10, 10, 40, 80)),
                                     (9, (180, 45, 11, 11, 45, 90)),
                                     (10, (200, 50, 13, 13, 50, 100)),
                                     (12, (240, 60, 15, 15, 60, 120))] {
            let scaled = reference_enemy(quarters).unwrap();
            assert_eq!((scaled.hp, scaled.attack, scaled.physical_defense,
                        scaled.magical_defense, scaled.speed, scaled.crit_quarters),
                       expected);
            assert_eq!((scaled.basic, scaled.skill, scaled.ultimate, scaled.ultimate_cost),
                       (unit.basic, unit.skill, unit.ultimate, unit.ultimate_cost));
        }
        assert!(reference_enemy(3).is_none() && reference_enemy(11).is_none());
        let generic = Prepared::new(&[unit], &[unit], 100).unwrap()
            .with_reference_benchmark(RatingProfile::Balanced).unwrap();
        assert!(generic.reference_benchmark);
        assert!(Prepared::against_enemies(&[unit], &[Enemy::Bear], 100).unwrap()
            .with_reference_benchmark(RatingProfile::Balanced).is_err());
    }

    pub(crate) struct FixedRollGuard(Option<u64>);
    impl FixedRollGuard {
        pub(crate) fn new(roll: u64) -> Self {
            Self(TEST_ROLL.with(|value| value.replace(Some(roll))))
        }
    }
    impl Drop for FixedRollGuard {
        fn drop(&mut self) {
            TEST_ROLL.with(|value| value.set(self.0));
        }
    }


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
    fn critical_hits_ignore_half_of_both_defenses() {
        let attacker = UnitSpec {
            attack: 100,
            crit_quarters: 400,
            ..target()
        };
        let defender = UnitSpec {
            hp: 1_000,
            physical_defense: 40,
            magical_defense: 20,
            ..target()
        };
        let prep = Prepared::new(&[attacker], &[defender], 10).unwrap();
        let _roll = FixedRollGuard::new(0);

        for (damage_type, expected_hp) in [
            (Damage::Physical, 880),
            (Damage::Magical, 865),
            (Damage::Mixed, 872),
        ] {
            let mut battle = Battle::new(&prep, 0, None);
            let strike = Strike {
                damage: damage_type,
                shape: Shape::Single,
                quarters: 4,
            };
            let hits = battle.resolve_targets(0, strike, &[1], 4, 0);
            assert!(hits.critical[0], "{damage_type:?} hit should critically strike");
            assert_eq!(
                battle.units[1].hp, expected_hp,
                "{damage_type:?} critical hit should penetrate half of both defenses"
            );
        }
    }

    #[test]
    fn critical_hits_can_penetrate_defense_that_blocks_normal_damage() {
        let attacker = UnitSpec {
            attack: 100,
            crit_quarters: 400,
            ..target()
        };
        let defender = UnitSpec {
            hp: 1_000,
            physical_defense: 150,
            ..target()
        };
        let prep = Prepared::new(&[attacker], &[defender], 10).unwrap();
        let _roll = FixedRollGuard::new(0);
        let mut battle = Battle::new(&prep, 0, None);
        let strike = Strike {
            damage: Damage::Physical,
            shape: Shape::Single,
            quarters: 4,
        };

        let hits = battle.resolve_targets(0, strike, &[1], 4, 0);

        assert!(hits.critical[0]);
        assert_eq!(battle.units[1].hp, 962);
    }

    #[test]
    fn critical_defense_ignore_adds_to_bears_sharp_claws() {
        let defender = UnitSpec {
            hp: 1_000,
            ..target()
        };
        let prep = Prepared::against_enemies(&[defender], &[Enemy::Bear], 10).unwrap();
        let _roll = FixedRollGuard::new(0);
        let mut battle = Battle::new(&prep, 0, None);
        let strike = Strike {
            damage: Damage::Physical,
            shape: Shape::Single,
            quarters: 4,
        };

        let hits = battle.resolve_targets(1, strike, &[0], 4, 0);

        assert!(hits.critical[0]);
        assert_eq!(battle.units[0].hp, 911);
    }

    #[test]
    fn random_stream_is_versioned() {
        let mut rng = Random(0);
        assert_eq!(rng.next(), 0xe220a8397b1dcdaf);
    }

    #[test]
    fn unit_multiplier_defense_matches_fraction_formula() {
        for attack in [1_i64, 2, 7, 20, 100, 1_000_000] {
            for physical in [-1_000_000, -3, 0, 1, 4, 100, 1_000_000] {
                for magical in [-1_000_000, -2, 0, 3, 9, 100, 1_000_000] {
                    let defenses = Defenses {
                        physical_defense: physical,
                        magical_defense: magical,
                    };
                    for damage in [Damage::Physical, Damage::Magical, Damage::Mixed, Damage::MixedTrue] {
                        let twice = match damage {
                            Damage::Physical => 2 * i64::from(physical),
                            Damage::Magical => 2 * i64::from(magical),
                            _ => i64::from(physical) + i64::from(magical),
                        };
                        let remaining = (2 * attack - twice).max(0);
                        let expected = if damage == Damage::MixedTrue {
                            rounded(attack * (remaining + 2 * attack), 4 * attack)
                        } else {
                            rounded(attack * remaining, 2 * attack)
                        };
                        assert_eq!(defended(attack, attack, defenses, damage), expected);
                    }
                }
            }
        }
    }








    #[test]
    fn reflection_resolves_after_all_direct_hits() {
        let shade = Character::Shade.spec().unwrap();
        let target = target();
        let prep = Prepared::new(&[shade], &[target, target], 20)
            .unwrap()
            .with_characters(&[Character::Shade, Character::Generic, Character::Generic])
            .unwrap()
            .with_runes(&[
                vec![],
                (0..4).map(|i| {
                    let mut rune = Rune {
                        set: RuneSet::Thorns,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense],
                    };
                    rune.stats.swap(0, i);
                    rune
                }).collect(),
                vec![],
            ])
            .unwrap();
        // Find a second roll that succeeds only with Shade's living bonus.
        let seed = (0..10_000)
            .find(|&seed| {
                let mut rng = Random(seed);
                rng.below(400);
                (40..60).contains(&rng.below(400))
            })
            .unwrap();
        let mut battle = Battle::new(&prep, seed, None);
        battle.units[0].hp = 1;
        battle.units[1].shield = 20;
        assert_eq!(battle.critical_chance(0), 60);
        let strike = Strike {
            damage: Damage::True,
            shape: Shape::Aoe,
            quarters: 4,
        };
        let hits = battle.resolve_targets(0, strike, &[1, 2], 4, 0);
        assert_eq!(battle.units[0].hp, 0);
        assert_eq!(battle.critical_chance(0), 40);
        assert!(hits.critical[1]);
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
    #[test]
    fn timed_speed_expires_after_target_turns() {
        let a = target();
        let prep = Prepared::new(&[a], &[UnitSpec { speed: 0, ..a }], 20).unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        assert_eq!(battle.take_turn(), Some(0));
        battle.speed_effect(0, 0, 400, 1).unwrap();
        battle.finish_turn(0).unwrap(); // applied during this turn
        assert_eq!(battle.take_turn(), Some(0));
        assert_eq!(
            battle.timeline.as_ref().unwrap().now,
            Ratio::new(1, 24).unwrap()
        );
        battle.finish_turn(0).unwrap(); // expires after the next target turn
        assert_eq!(battle.take_turn(), Some(1));
        assert_eq!(
            battle.timeline.as_ref().unwrap().now,
            Ratio::new(1, 20).unwrap()
        );
        assert!(battle.speed_effects.is_empty());
    }

    #[test]
    fn stunned_units_cannot_ultimate_or_follow_up() {
        let a = UnitSpec {
            follow_up: Some(Strike {
                damage: Damage::True,
                shape: Shape::Single,
                quarters: 2,
            }),
            follow_up_charges: 2,
            ..target()
        };
        let prep = Prepared::new(&[a, a], &[a], 20).unwrap();
        let mut events = Vec::new();
        {
            let mut battle = Battle::new(&prep, 0, Some(&mut events));
            battle.units[1].stunned = 1;
            battle.units[1].energy = 100;
            battle.ultimates();
            let strike = Strike {
                damage: Damage::True,
                shape: Shape::Single,
                quarters: 2,
            };
            battle.ability(0, Ability::Strike(strike), true);
            assert_eq!(battle.units[1].energy, 100);
            assert_eq!(battle.units[1].charges, 2);
        }
        assert!(!events.contains(&Event::Ultimate(1)));
        assert!(!events.contains(&Event::FollowUp(1)));
    }

    #[test]
    fn speed_efficiency_matches_design_examples() {
        for (speed, rate) in [(-100, 10), (-10, 10), (0, 20), (10, 30),
                              (20, 40), (28, 48), (30, 50), (40, 60), (60, 80)] {
            assert_eq!(speed_rate(speed), rate);
            let unit = UnitSpec { speed, ..target() };
            let prep = Prepared::new(&[unit], &[unit], 100).unwrap();
            assert_eq!(prep.units[0].speed, speed.max(-10));
            let mut battle = Battle::new(&prep, 0, None);
            // Forty fixed cycles contain exactly rate turns per side.
            let turns_per_side = rate;
            for _ in 0..turns_per_side * 2 {
                assert!(battle.take_turn().is_some());
            }
            assert_eq!(battle.units[0].turns, turns_per_side);
            assert_eq!(battle.units[1].turns, turns_per_side);
        }
    }

    #[test]
    fn other_units_do_not_change_a_units_speed() {
        let unit = UnitSpec { speed: 30, ..target() };
        let slow = UnitSpec { speed: -10, ..target() };
        let fast = UnitSpec { speed: 100, ..target() };
        for teammate in [slow, fast] {
            let prep = Prepared::new(&[unit, teammate], &[slow], 100).unwrap();
            assert_eq!(prep.rate(0), 50);
            let mut battle = Battle::new(&prep, 0, None);
            while battle.units[0].turns < 5 {
                battle.take_turn().unwrap();
            }
            assert_eq!(battle.units[0].turns, 5);
            // The enemy is tied at the fifth turn boundary and acts afterward.
            assert_eq!(battle.units[2].turns, 0);
        }
    }

    #[test]
    fn signed_speed_modifiers_round_and_preserve_progress() {
        let slow = UnitSpec { speed: -5, ..target() };
        let prep = Prepared::new(&[target()], &[slow], 100).unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        assert_eq!(battle.take_turn(), Some(0));
        battle.speed_effect(0, 1, -100, 2).unwrap();
        // -25% of the magnitude of -5 rounds to -1, giving -6.
        assert_eq!(battle.current_speed(1), -6);
        battle.speed_effect(0, 1, -4000, 2).unwrap();
        assert_eq!(battle.current_speed(1), -10);
        assert_eq!(battle.take_turn(), Some(0));
        // At t=1/40, the slow unit had 15/40 progress. The next
        // speed change keeps that progress and earns the rest at 10 units.
        let progress = battle.timeline.as_ref().unwrap().progress_at_now(1).unwrap();
        assert_eq!(progress, Ratio::new(5, 8).unwrap());
    }

    #[test]
    fn minimum_speed_keeps_turns_moving() {
        let a = UnitSpec {
            skill: Ability::SpeedSelf {
                percent_quarters: -400,
                turns: 1,
            },
            ultimate: Ability::SpeedSelf {
                percent_quarters: -400,
                turns: 1,
            },
            ..target()
        };
        let prep = Prepared::new(&[a], &[a], 20).unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        battle.speed_effect(0, 0, -400, 1).unwrap();
        battle.speed_effect(1, 1, -400, 1).unwrap();
        assert_eq!(battle.current_speed(0), 0);
        assert!(battle.take_turn().is_some());
        battle.speed_effect(0, 0, -2000, 1).unwrap();
        assert_eq!(battle.current_speed(0), -10);
        assert!(!battle.stalled);
    }
}
