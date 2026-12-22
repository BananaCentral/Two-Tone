//! Deterministic, headless Two-Tone simulation prototype.
//! See Documentation/Reborn Rust Prototype.md for supported rules and limitations.

use std::collections::HashMap;
use std::thread;

mod characters;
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
pub const RULES_VERSION: u32 = 19;
pub const RNG_VERSION: u32 = 1;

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
    pub distributed: bool,
}
#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Ability {
    Strike(Strike),
    HealTeam(u16),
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
    enemies: Vec<Option<Enemy>>,
    has_enemies: bool,
    runes: Vec<runes::Loadout>,
    has_runes: bool,
    rune_equipped: bool,
    rating_profile: Option<RatingProfile>,
    #[cfg(test)]
    legacy_timing: bool,
}

const RATE_UNITS_PER_CYCLE: u32 = 40;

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
                if matches!(a, Ability::Strike(s) if s.quarters == 0) {
                    return Err("strike multiplier must be positive");
                }
                if matches!(
                    a,
                    Ability::AdvanceSelf(0)
                        | Ability::AdvanceAlly(0)
                        | Ability::DelayEnemy(0)
                        | Ability::StunEnemy(0)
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
            enemies: vec![None; allies.len() + enemies.len()],
            has_enemies: false,
            runes: vec![runes::Loadout::default(); allies.len() + enemies.len()],
            has_runes: false,
            rune_equipped: false,
            rating_profile: None,
            #[cfg(test)]
            legacy_timing: false,
        })
    }

    #[cfg(test)]
    fn use_legacy_reference(&mut self) {
        self.legacy_timing = true;
        for (i, enemy) in self.enemies.iter().enumerate() {
            if let Some(enemy) = enemy {
                self.units[i] = enemy.legacy_spec();
            }
        }
    }

    fn legacy_enemy_rules(&self) -> bool {
        #[cfg(test)]
        { self.legacy_timing }
        #[cfg(not(test))]
        { false }
    }

    /// Scheduler rate in units of 1/40 turn per fixed cycle.
    fn rate(&self, i: usize) -> u32 {
        #[cfg(test)]
        if self.legacy_timing {
            return self.units[i].speed as u32;
        }
        speed_rate(self.units[i].speed)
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
        self.characters = characters.to_vec();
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
    static PARITY_ROLL: std::cell::Cell<Option<u64>> = const { std::cell::Cell::new(None) };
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
        if let Some(roll) = PARITY_ROLL.with(std::cell::Cell::get) {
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
        distributed: bool,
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
        execute: bool,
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
    },
}
#[inline(always)]
fn emit(trace: &mut Option<&mut Vec<Event>>, event: Event) {
    if let Some(events) = trace.as_mut() {
        events.push(event);
    }
}
// Positive integer nearest rounding, halves upward.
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
                energy: if i < prep.split || prep.characters[i] != Character::Generic {
                    rounded(i64::from(spec.ultimate_cost) * 40, 100) as u32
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
            opportunity: 0,
            enemy_state: prep
                .has_enemies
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
    /// Percentage modifiers apply to the magnitude of the base stat so a
    /// slow cannot increase a negative Speed. Tiger's Swift uses base 48.
    fn current_speed(&self, target: usize) -> i32 {
        let modifier: i64 = self.speed_effects.iter()
            .filter(|e| e.target == target)
            .map(|e| i64::from(e.percent_quarters))
            .sum();
        let (base, bonus) = if self.prep.enemies[target] == Some(Enemy::Tiger) {
            (if self.prep.legacy_enemy_rules() { 40_i64 } else { 48_i64 }, 200_i64)
        } else {
            (i64::from(self.prep.units[target].speed), 0)
        };
        #[cfg(test)]
        if self.prep.legacy_timing {
            return ((base * (400 + bonus + modifier).max(0) + 200) / 400) as i32;
        }
        let scaled = base * 400 + base.abs() * (bonus + modifier);
        let rounded = if scaled >= 0 { (scaled + 200) / 400 } else { -((-scaled + 200) / 400) };
        rounded.clamp(-10, i64::from(i32::MAX)) as i32
    }

    fn update_speed(&mut self, target: usize) -> Option<()> {
        if !self.wide_mode {
            self.ensure_timeline()?;
        }
        let speed = self.current_speed(target);
        let rate = speed_rate(speed);
        #[cfg(test)]
        let rate = if self.prep.legacy_timing { speed.max(0) as u32 } else { rate };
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
            .strike_hits(actor, strike, None, u32::from(strike.quarters), 0)
            .is_empty()
    }
    fn strike_hits(
        &mut self,
        actor: usize,
        strike: Strike,
        primary: Option<usize>,
        quarters: u32,
        amplification: u32,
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
        self.resolve_targets(actor, strike, &targets[..n], quarters, amplification)
    }
    fn resolve_targets(
        &mut self,
        actor: usize,
        strike: Strike,
        targets: &[usize],
        quarters: u32,
        amplification: u32,
    ) -> HitSet {
        let n = targets.len();
        let attack = self.effective_attack(actor);
        let total = rounded(attack * i64::from(quarters), 4);
        let total = rounded(total * (100 + i64::from(amplification)), 100);
        // Reflection resolves after all direct hits in the reference engine.
        let crit = self.critical_chance(actor);
        let mut absorbed_by_target = [0; MAX_TEAM];
        let mut hits = HitSet::default();
        for (position, &target) in targets[..n].iter().enumerate() {
            let raw = if strike.distributed && n > 1 {
                total / n as i64 + i64::from((position as i64) < total % n as i64)
            } else {
                total
            };
            let mut damage = if strike.damage == Damage::True {
                if attack == 0 {
                    0
                } else {
                    raw
                }
            } else {
                let defense = self.effective_defense(actor, target);
                if self.prep.enemies[actor] == Some(Enemy::Bear) {
                    defended_ignoring(raw, attack, defense, strike.damage, 25)
                } else {
                    defended(raw, attack, defense, strike.damage)
                }
            };
            let after_defense = damage;
            let vulnerability = self.vulnerability(target);
            damage = rounded(damage * (100 + vulnerability), 100);
            if self.enemy_state.is_some() {
                damage = rounded(damage * (100 - self.enemy_fortified(target)), 100);
            }
            let critical = damage > 0 && crit > 0 && self.rng.below(400) < u64::from(crit);
            if critical {
                damage = if self.rune_state.is_some() {
                    self.rune_critical_damage(actor, damage)
                } else {
                    rounded(damage * 3, 2)
                };
            }
            let absorbed = self.units[target].shield.min(damage);
            let shield_before = self.units[target].shield;
            self.units[target].shield -= absorbed;
            let hp_before = self.units[target].hp;
            let lost = self.units[target].hp.min(damage - absorbed);
            self.units[target].hp -= lost;
            let critical_multiplier_percent = if critical {
                150 + if self.trace.is_some() && self.rune_state.is_some() {
                    rounded(
                        i64::from(self.prep.runes[actor].value(RuneSet::Sharpness, 50)) * 3,
                        2,
                    ) as u32
                } else {
                    0
                }
            } else {
                100
            };
            emit(
                &mut self.trace,
                Event::HitResolved {
                    source: actor,
                    target,
                    damage: strike.damage,
                    shape: strike.shape,
                    distributed: strike.distributed,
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
                        execute: false,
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
            Ability::StunEnemy(turns) => {
                if let Some(target) = self.random_living(1 - side, None) {
                    // Stun stacking is unspecified in the legacy standard.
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
                        let before = self.units[i].shield;
                        self.units[i].shield = before.saturating_add(amount);
                        self.trace_shield_change(actor, i, before, self.units[i].shield);
                        emit(&mut self.trace, Event::Shield { target: i, amount });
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
            if self.units[i].hp <= 0
                || self.prep.enemies[i].is_some()
                || !self.character_ultimate_available(i)
                || self.units[i].stunned > 0
                || !self.alive(0)
                || !self.alive(1)
            {
                continue;
            }
            let spec = self.prep.units[i];
            let cost = self.energy_cost(i);
            if self.units[i].energy >= cost {
                if self.prep.characters[i] != Character::Generic && !self.rating_ultimate() {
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
                        battle.ability(i, spec.ultimate, true);
                    } else {
                        battle.character_ultimate(i);
                    }
                    if battle.rune_state.is_some() {
                        battle.rune_ultimate(i);
                    }
                });
            }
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
            if battle.prep.has_enemies {
                battle.enemy_start(actor);
            }
            if battle.prep.has_characters && battle.units[actor].hp > 0 {
                battle.extended_start(actor);
            }
        });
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

    pub(crate) struct FixedRollGuard(Option<u64>);
    impl FixedRollGuard {
        pub(crate) fn new(roll: u64) -> Self {
            Self(PARITY_ROLL.with(|value| value.replace(Some(roll))))
        }
    }
    impl Drop for FixedRollGuard {
        fn drop(&mut self) {
            PARITY_ROLL.with(|value| value.set(self.0));
        }
    }

    #[test]
    fn legacy_scripted_battles_match_python_turn_by_turn() {
        let fixture = include_str!("../parity/battles.txt");
        let rows: Vec<_> = fixture
            .lines()
            .filter(|line| !line.starts_with('#'))
            .collect();
        for scenario in ["strikes", "support", "reactions", "tempo"] {
            for roll in [0_u64, 60, 89, 99, 399] {
                let _guard = FixedRollGuard::new(roll);
                let (characters, enemies) = match scenario {
                    "strikes" => (
                        vec![Character::Dylan, Character::Lily],
                        vec![Enemy::Monkey, Enemy::Slime],
                    ),
                    "support" => (
                        vec![Character::Dawn, Character::Logan],
                        vec![Enemy::Tiger, Enemy::Bear],
                    ),
                    "reactions" => (
                        vec![
                            Character::Soul,
                            Character::Luna,
                            Character::Shade,
                            Character::Aurora,
                        ],
                        vec![Enemy::Bear, Enemy::Unicorn, Enemy::Slime, Enemy::Tiger],
                    ),
                    _ => (
                        vec![
                            Character::Tsunade,
                            Character::Angel,
                            Character::Lily,
                            Character::Dylan,
                        ],
                        vec![Enemy::Goblin, Enemy::Monkey, Enemy::Unicorn, Enemy::Bear],
                    ),
                };
                let allies: Vec<_> = characters
                    .iter()
                    .map(|character| {
                        let mut spec = reference_character_spec(*character);
                        spec.hp *= 6;
                        spec
                    })
                    .collect();
                let count = allies.len();
                let mut prep = Prepared::against_enemies(&allies, &enemies, 120).unwrap();
                prep.use_legacy_reference();
                for unit in &mut prep.units[count..] {
                    unit.hp *= 6;
                }
                let mut ids = characters.clone();
                ids.extend(vec![Character::Generic; enemies.len()]);
                prep = prep.with_characters(&ids).unwrap();
                if scenario != "strikes" {
                    let stats = [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense];
                    let pieces = |set| vec![Rune { set, stats }; 2];
                    let mut equipment = match scenario {
                        "support" => vec![
                            pieces(RuneSet::DarkMatter),
                            pieces(RuneSet::Unity),
                            vec![],
                            vec![],
                        ],
                        "reactions" => vec![
                            vec![],
                            [pieces(RuneSet::Aftermath), pieces(RuneSet::Sharpness)].concat(),
                            [pieces(RuneSet::Thorns), pieces(RuneSet::EternalSun)].concat(),
                            vec![],
                            vec![],
                            vec![],
                            vec![],
                            vec![],
                        ],
                        _ => vec![
                            [pieces(RuneSet::Recycle), pieces(RuneSet::Amplify)].concat(),
                            pieces(RuneSet::EternalSun),
                            pieces(RuneSet::Aftermath),
                            vec![],
                            vec![],
                            vec![],
                            vec![],
                            vec![],
                        ],
                    };
                    for slots in &mut equipment {
                        for (i, rune) in slots.iter_mut().enumerate() {
                            rune.stats.swap(0, i);
                        }
                    }
                    prep = prep.with_runes(&equipment).unwrap();
                }
                // The Python fixture uses the historical timing rules.
                let mut events = Vec::new();
                let mut battle = Battle::new(&prep, 0, Some(&mut events));
                let mut steps = 0;
                for line in rows.iter().filter(|line| {
                    let mut fields = line.split_whitespace();
                    fields.next() == Some(scenario)
                        && fields.next() == Some(roll.to_string().as_str())
                }) {
                    let mut sections = line.split(" | ");
                    let snapshot = sections.next().unwrap();
                    let progress = sections.next().unwrap();
                    let expected_hits = sections.next().unwrap();
                    let expected_statuses = sections.next().unwrap();
                    let fields: Vec<_> = snapshot.split_whitespace().collect();
                    steps += 1;
                    let event_start = battle.trace.as_ref().unwrap().len();
                    assert!(battle.step(), "battle ended before {line}");
                    let hits = battle.trace.as_ref().unwrap()[event_start..]
                        .iter()
                        .filter_map(|event| match event {
                            Event::Damage {
                                source,
                                target,
                                hp_lost,
                                absorbed,
                            } => Some(format!("{source}:{target}:{hp_lost}:{absorbed}")),
                            _ => None,
                        })
                        .collect::<Vec<_>>()
                        .join(" ");
                    assert_eq!(
                        if hits.is_empty() { "-" } else { &hits },
                        expected_hits,
                        "damage order: {line}"
                    );
                    assert_eq!(
                        battle.last_actor,
                        Some(fields[3].parse().unwrap()),
                        "{line}"
                    );
                    assert_eq!(battle.sp[0], fields[4].parse().unwrap(), "{line}");
                    let mut actual = Vec::new();
                    for i in 0..ids.len() {
                        let unit = battle.units[i];
                        actual.extend([
                            unit.hp,
                            unit.shield,
                            i64::from(unit.energy),
                            i64::from(unit.stunned),
                            battle.vulnerability(i),
                        ]);
                    }
                    let expected: Vec<i64> =
                        fields[5..].iter().map(|v| v.parse().unwrap()).collect();
                    assert_eq!(actual, expected, "{line}");
                    let actual_statuses: Vec<i64> = (0..ids.len())
                        .flat_map(|i| battle.parity_status(i))
                        .collect();
                    let expected_statuses: Vec<i64> = expected_statuses
                        .split_whitespace()
                        .map(|v| v.parse().unwrap())
                        .collect();
                    assert_eq!(actual_statuses.len(), expected_statuses.len());
                    for (i, (actual, expected)) in actual_statuses
                        .as_chunks::<13>().0.iter()
                        .zip(expected_statuses.as_chunks::<13>().0.iter())
                        .enumerate()
                    {
                        assert_eq!(
                            actual, expected,
                            "statuses: {scenario} {roll} step {steps} unit {i}"
                        );
                    }
                    let progress: Vec<_> = progress.split_whitespace().collect();
                    for (i, expected) in progress.iter().enumerate() {
                        let value = if battle.units[i].hp <= 0 {
                            Ratio::ZERO
                        } else if let Some(timeline) = &battle.timeline {
                            timeline.progress_at_now(i).unwrap()
                        } else {
                            let last = battle.last_actor.unwrap();
                            let n = i128::from(battle.units[last].turns);
                            let d = i128::from(prep.rate(last));
                            Ratio::new(
                                n * i128::from(prep.rate(i))
                                    - i128::from(battle.units[i].turns) * d,
                                d,
                            )
                            .unwrap()
                        };
                        assert_eq!(
                            format!("{}/{}", value.n, value.d),
                            *expected,
                            "unit {i}, {line}"
                        );
                    }
                }
                assert!(steps > 0);
                if steps < 120 {
                    assert!(
                        !battle.step(),
                        "unexpected extra turn in {scenario} at {roll}"
                    );
                }
                let end = format!("# end {scenario} {roll} ");
                let expected = fixture
                    .lines()
                    .find_map(|line| line.strip_prefix(&end))
                    .unwrap();
                let outcome = if !battle.alive(1) {
                    "ally"
                } else if !battle.alive(0) {
                    "enemy"
                } else {
                    "limit"
                };
                assert_eq!(outcome, expected, "{scenario} {roll}");
            }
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
    fn damage_matches_python_reference_cases() {
        for line in include_str!("../parity/damage.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<_> = line.split_whitespace().collect();
            let number = |i: usize| fields[i].parse::<i64>().unwrap();
            let damage = match fields[4] {
                "physical" => Damage::Physical,
                "magical" => Damage::Magical,
                "mixed" => Damage::Mixed,
                "mixed_true" => Damage::MixedTrue,
                "true" => Damage::True,
                _ => panic!("unknown damage type"),
            };
            let spec = UnitSpec {
                physical_defense: number(2) as i32,
                magical_defense: number(3) as i32,
                ..target()
            };
            assert_eq!(
                defended_ignoring(number(0), number(1), spec, damage, number(5)),
                number(6),
                "{line}"
            );
        }
    }

    // Historical Python fixtures retain their original balance values.
    pub(crate) fn reference_character_spec(character: Character) -> UnitSpec {
        let mut spec = character.spec().unwrap();
        let name = format!("{character:?}").to_lowercase();
        let row = include_str!("../parity/stats.txt")
            .lines()
            .find(|line| line.split_whitespace().next() == Some(name.as_str()))
            .unwrap();
        let values: Vec<i64> = row.split_whitespace().skip(1).map(|v| v.parse().unwrap()).collect();
        spec.hp = values[0] as i32;
        spec.attack = values[1] as i32;
        spec.physical_defense = values[2] as i32;
        spec.magical_defense = values[3] as i32;
        spec.speed = values[4] as i32;
        spec.crit_quarters = values[5] as u16;
        spec
    }

    #[test]
    fn character_stats_match_current_balance() {
        let characters = [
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
        ];
        let specs = characters.into_iter()
            .map(|c| (format!("{c:?}").to_lowercase(), c.spec().unwrap()));
        let rows: Vec<_> = include_str!("../parity/stats.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
            .collect();
        assert_eq!(rows.len(), 16);
        for ((name, spec), line) in specs.zip(rows.into_iter().take(characters.len())) {
            let fields: Vec<_> = line.split_whitespace().collect();
            assert_eq!(name, fields[0]);
            let expected: Vec<i64> = fields[1..].iter().map(|v| v.parse().unwrap()).collect();
            let actual = [
                i64::from(spec.hp),
                i64::from(spec.attack),
                i64::from(spec.physical_defense),
                i64::from(spec.magical_defense),
                i64::from(spec.speed),
                i64::from(spec.crit_quarters),
                i64::from(spec.ultimate_cost),
            ];
            let updated: Option<[i64; 7]> = match name.as_str() {
                "dylan" => Some([48, 28, 2, 2, 32, 64, 100]),
                "luna" => Some([112, 20, 3, 3, 28, 40, 100]),
                "lily" => Some([80, 16, 3, 5, 32, 40, 90]),
                "aurora" => Some([112, 12, 5, 5, 40, 0, 110]),
                "shade" => Some([112, 20, 3, 3, 28, 40, 120]),
                "angel" => Some([96, 24, 3, 3, 28, 40, 100]),
                "dawn" => Some([64, 32, 3, 7, 32, 0, 80]),
                "logan" => Some([128, 12, 8, 8, 12, 0, 100]),
                "tsunade" => Some([112, 28, 7, 3, 4, 40, 100]),
                _ => None,
            };
            let expected = updated.map_or(expected, |values| values.to_vec());
            assert_eq!(actual.as_slice(), expected, "{name}");
        }
    }

    #[test]
    fn basic_attacks_match_python_reference() {
        let characters = [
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
        ];
        let rows: Vec<_> = include_str!("../parity/basics.txt")
            .lines()
            .filter(|line| !line.starts_with('#'))
            .collect();
        assert_eq!(rows.len(), characters.len());
        for (character, line) in characters.into_iter().zip(rows) {
            let fields: Vec<_> = line.split_whitespace().collect();
            assert_eq!(format!("{character:?}").to_lowercase(), fields[0]);
            let mut actor = reference_character_spec(character);
            actor.crit_quarters = 0;
            let target = UnitSpec {
                hp: 1000,
                magical_defense: 6,
                ..target()
            };
            let prep = Prepared::new(&[actor], &[target], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.sp[0] = 0;
            if character.extended() {
                battle.extended_basic(0);
            } else {
                battle.character_turn(0);
            }
            let actual = [
                battle.units[0].hp,
                battle.units[1].hp,
                battle.units[0].shield,
                battle.units[1].shield,
                i64::from(battle.units[0].energy),
                i64::from(battle.sp[0]),
            ];
            let expected: Vec<i64> = fields[1..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }

    #[test]
    fn skills_match_python_reference() {
        let characters = [
            Character::Dylan,
            Character::Luna,
            Character::Logan,
            Character::Lily,
            Character::Tsunade,
            Character::Angel,
            Character::Aurora,
            Character::Shade,
        ];
        let rows: Vec<_> = include_str!("../parity/skills.txt")
            .lines()
            .filter(|line| !line.starts_with('#'))
            .collect();
        assert_eq!(rows.len(), characters.len());
        for (character, line) in characters.into_iter().zip(rows) {
            let fields: Vec<_> = line.split_whitespace().collect();
            assert_eq!(format!("{character:?}").to_lowercase(), fields[0]);
            let mut actor = reference_character_spec(character);
            actor.crit_quarters = 0;
            let target = UnitSpec {
                hp: 1000,
                magical_defense: 6,
                ..target()
            };
            let prep = Prepared::new(&[actor], &[target], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.sp[0] = 3;
            if character == Character::Shade {
                battle.shade_eclipse(0);
            } else {
                battle.character_turn(0);
            }
            let actual = [
                battle.units[0].hp,
                battle.units[1].hp,
                battle.units[0].shield,
                battle.units[1].shield,
                i64::from(battle.units[0].energy),
                i64::from(battle.sp[0]),
            ];
            let expected: Vec<i64> = fields[1..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }

    #[test]
    fn soul_and_dawn_rotations_match_python_reference() {
        let rows: Vec<_> = include_str!("../parity/rotations.txt")
            .lines()
            .filter(|line| !line.starts_with('#'))
            .collect();
        assert_eq!(rows.len(), 2);
        for (character, line) in [Character::Soul, Character::Dawn].into_iter().zip(rows) {
            let fields: Vec<_> = line.split_whitespace().collect();
            assert_eq!(format!("{character:?}").to_lowercase(), fields[0]);
            let mut actor = reference_character_spec(character);
            actor.crit_quarters = 0;
            let friend = UnitSpec {
                hp: 100,
                magical_defense: 6,
                ..target()
            };
            let enemy = UnitSpec {
                hp: 1000,
                magical_defense: 6,
                ..target()
            };
            let prep = Prepared::new(&[actor, friend], &[enemy], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic, Character::Generic])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.sp_cap[0] = 7;
            battle.sp[0] = 7;
            battle.character_turn(0);
            let actual = [
                i64::from(battle.units[0].energy),
                i64::from(battle.character_state[1].amplification),
                battle.units[2].hp,
                i64::from(battle.sp[0]),
            ];
            let expected: Vec<i64> = fields[1..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }

    #[test]
    fn ultimates_match_python_reference() {
        let characters = [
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
        ];
        let rows: Vec<_> = include_str!("../parity/ultimates.txt")
            .lines()
            .filter(|line| !line.starts_with('#'))
            .collect();
        assert_eq!(rows.len(), characters.len());
        for (character, line) in characters.into_iter().zip(rows) {
            let fields: Vec<_> = line.split_whitespace().collect();
            assert_eq!(format!("{character:?}").to_lowercase(), fields[0]);
            let mut actor = reference_character_spec(character);
            actor.crit_quarters = 0;
            let friend = UnitSpec {
                hp: 100,
                magical_defense: 6,
                ..target()
            };
            let enemy = UnitSpec {
                hp: 1000,
                magical_defense: 6,
                ..target()
            };
            let prep = Prepared::new(&[actor, friend], &[enemy], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic, Character::Generic])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.sp[0] = 3;
            battle.units[0].energy = u32::from(actor.ultimate_cost);
            battle.units[1].hp = 50;
            battle.units[0].energy -= u32::from(actor.ultimate_cost);
            battle.character_ultimate(0);
            let actual = [
                battle.units[0].hp,
                battle.units[1].hp,
                battle.units[2].hp,
                i64::from(battle.units[0].energy),
                i64::from(battle.units[1].energy),
                i64::from(battle.sp[0]),
            ];
            let expected: Vec<i64> = fields[1..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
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
                (40..50).contains(&rng.below(400))
            })
            .unwrap();
        let mut battle = Battle::new(&prep, seed, None);
        battle.units[0].hp = 1;
        battle.units[1].shield = 20;
        assert_eq!(battle.critical_chance(0), 50);
        let strike = Strike {
            damage: Damage::True,
            shape: Shape::Aoe,
            quarters: 4,
            distributed: false,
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
                distributed: false,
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
                distributed: false,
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
