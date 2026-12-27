//! Initial real-kit workload. Rules follow the current character sheets and balance parameters.
use super::RuneStat;
use super::{emit, rounded, Ability, Battle, Damage, Event, Shape, Strike, UnitSpec, MAX_TEAM};

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Character {
    Generic,
    Soul,
    Dawn,
    Dylan,
    Luna,
    Logan,
    Lily,
    Tsunade,
    Angel,
    Aurora,
    Shade,
    Zero,
}

fn strike(damage: Damage, shape: Shape, quarters: u8) -> Strike {
    Strike {
        damage,
        shape,
        quarters,
    }
}

impl Character {
    pub(super) fn action_name(self, kind: &str) -> &'static str {
        match (self, kind) {
            (Self::Soul, "skill") => "soul.enhance",
            (Self::Soul, "basic") => "soul.basic_attack",
            (Self::Soul, _) => "soul.lethal_slash",
            (Self::Dawn, "skill") => "dawn.sponsor",
            (Self::Dawn, "basic") => "dawn.basic_attack",
            (Self::Dawn, _) => "dawn.investment_ultimate",
            (Self::Dylan, "skill") => "dylan.first_strike",
            (Self::Dylan, "basic") => "dylan.basic_attack",
            (Self::Dylan, _) => "dylan.ambush",
            (Self::Luna, "skill") => "luna.exposed",
            (Self::Luna, "basic") => "luna.basic_attack",
            (Self::Luna, _) => "luna.meteor_shower",
            (Self::Logan, "skill") => "logan.blood_shield",
            (Self::Logan, "basic") => "logan.basic_attack",
            (Self::Logan, _) => "logan.blood_thirst",
            (Self::Lily, "skill") => "lily.arcane_acid",
            (Self::Lily, "basic") => "lily.basic_attack",
            (Self::Lily, _) => "lily.primordial_energy",
            (Self::Tsunade, "skill") => "tsunade.body_slam",
            (Self::Tsunade, "basic") => "tsunade.basic_attack",
            (Self::Tsunade, _) => "tsunade.thrash",
            (Self::Angel, "skill") => "angel.tidal_wave",
            (Self::Angel, "basic") => "angel.basic_attack",
            (Self::Angel, _) => "angel.monsoon_spring",
            (Self::Aurora, "skill") => "aurora.radiant_glow",
            (Self::Aurora, "basic") => "aurora.basic_attack",
            (Self::Aurora, _) => "aurora.prismatic_field",
            (Self::Shade, "skill") => "shade.eclipse",
            (Self::Shade, "basic") => "shade.basic_attack",
            (Self::Shade, _) => "shade.desolated_prison",
            (Self::Zero, "skill") => "zero.mesh",
            (Self::Zero, "basic") => "zero.basic_attack",
            (Self::Zero, _) => "zero.screening",
            _ => "combat.action",
        }
    }

    /// Allocation points in HP, Attack, Physical Defense, Magical Defense, Speed, Crit order.
    pub fn stat_budget(self) -> Option<[u16; 6]> {
        Some(match self {
            Self::Soul => [100, 100, 100, 100, 100, 100],
            Self::Dawn => [80, 160, 60, 140, 160, 0],
            Self::Dylan => [60, 140, 40, 40, 160, 160],
            Self::Luna => [140, 100, 60, 60, 140, 100],
            Self::Logan => [160, 60, 160, 160, 60, 0],
            Self::Lily => [100, 80, 60, 100, 160, 100],
            Self::Tsunade => [140, 140, 140, 60, 20, 100],
            Self::Angel => [120, 120, 60, 60, 140, 100],
            Self::Aurora => [160, 0, 100, 100, 240, 0],
            Self::Shade => [140, 100, 60, 60, 140, 100],
            Self::Zero => [100, 100, 60, 60, 160, 120],
            Self::Generic => return None,
        })
    }

    /// Base combat stats and ordinary action descriptions. Kit-specific effects are
    /// resolved by the character handlers. Generic has no canonical stats.
    pub fn spec(self) -> Option<UnitSpec> {
        let [hp, attack, pd, md, speed, crit] = self.stat_budget()?;
        let hp = i32::from(RuneStat::Hp.from_budget(hp));
        let attack = i32::from(RuneStat::Attack.from_budget(attack));
        let pd = i32::from(RuneStat::PhysicalDefense.from_budget(pd));
        let md = i32::from(RuneStat::MagicalDefense.from_budget(md));
        let speed = RuneStat::Speed.from_budget(speed);
        let crit = RuneStat::CriticalChance.from_budget(crit);
        let (basic, skill, ult, cost, follow) = match self {
            Self::Generic => return None,
            Self::Soul => (
                strike(Damage::True, Shape::Single, 3),
                None,
                strike(Damage::True, Shape::Aoe, 5),
                100,
                Some(strike(Damage::True, Shape::Single, 1)),
            ),
            Self::Dawn => (
                strike(Damage::Magical, Shape::Single, 4),
                None,
                strike(Damage::True, Shape::Single, 1),
                80,
                None,
            ),
            Self::Dylan => (
                strike(Damage::Physical, Shape::Blast, 2),
                Some(strike(Damage::Physical, Shape::Single, 8)),
                strike(Damage::Physical, Shape::Aoe, 5),
                100,
                None,
            ),
            Self::Luna => (
                strike(Damage::Mixed, Shape::Aoe, 4),
                Some(strike(Damage::Mixed, Shape::Aoe, 6)),
                strike(Damage::Mixed, Shape::Aoe, 4),
                100,
                None,
            ),
            Self::Logan => (
                strike(Damage::Magical, Shape::Blast, 4),
                None,
                strike(Damage::Magical, Shape::Aoe, 6),
                100,
                None,
            ),
            Self::Lily => (
                strike(Damage::Magical, Shape::Aoe, 2),
                Some(strike(Damage::Magical, Shape::Aoe, 3)),
                strike(Damage::Magical, Shape::Aoe, 5),
                90,
                None,
            ),
            Self::Tsunade => (
                strike(Damage::Physical, Shape::Single, 3),
                Some(strike(Damage::Physical, Shape::Blast, 4)),
                strike(Damage::Physical, Shape::Aoe, 5),
                100,
                None,
            ),
            Self::Angel => (
                strike(Damage::Magical, Shape::Single, 3),
                Some(strike(Damage::Magical, Shape::Aoe, 2)),
                strike(Damage::True, Shape::Single, 1),
                100,
                None,
            ),
            Self::Aurora => (
                strike(Damage::True, Shape::Aoe, 1),
                None,
                strike(Damage::True, Shape::Aoe, 5),
                100,
                None,
            ),
            Self::Zero => (
                strike(Damage::Magical, Shape::Aoe, 1),
                None,
                strike(Damage::Magical, Shape::Aoe, 5),
                80,
                None,
            ),
            Self::Shade => (
                strike(Damage::Mixed, Shape::Aoe, 1),
                None,
                strike(Damage::True, Shape::Single, 1),
                120,
                None,
            ),
        };
        Some(UnitSpec {
            hp,
            attack,
            physical_defense: pd,
            magical_defense: md,
            speed: i32::from(speed),
            crit_quarters: crit,
            basic: Ability::Strike(basic),
            // Non-damaging character actions are handled by the kit.
            skill: if self == Self::Zero { Ability::Cleanse } else { Ability::Strike(skill.unwrap_or(basic)) },
            ultimate: Ability::Strike(ult),
            ultimate_cost: cost,
            follow_up: follow,
            follow_up_charges: if self == Self::Soul { 5 } else { 0 },
        })
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Timed {
    remaining: u8,
    applied_on_turn: u32,
    source: u8,
}

#[derive(Clone, Copy)]
enum TimedKind {
    DylanMark,
    Ricochet,
    Exposed(usize),
    Critical(usize),
}

impl TimedKind {
    fn names(
        self,
    ) -> (
        &'static str,
        Option<&'static str>,
        &'static str,
        &'static str,
    ) {
        match self {
            Self::DylanMark => ("dylan.lethality", None, "effect.mark", "turn_start"),
            Self::Ricochet => ("luna.ricochet", None, "effect.mark", "turn_start"),
            Self::Exposed(i) => (
                ["luna.exposed.1", "luna.exposed.2"][i],
                Some(
                    [
                        "luna.exposed.vulnerability.1",
                        "luna.exposed.vulnerability.2",
                    ][i],
                ),
                "effect.mark",
                "turn_start",
            ),
            Self::Critical(i) => (
                [
                    "dylan.critical.1",
                    "dylan.critical.2",
                    "dylan.critical.3",
                    "dylan.critical.4",
                    "dylan.critical.5",
                ][i],
                None,
                "effect.buff",
                "turn_end",
            ),
        }
    }
}
impl Timed {
    fn set(&mut self, turns: u8, current: u32) {
        self.remaining = turns;
        self.applied_on_turn = current;
    }
    fn tick(&mut self, current: u32) {
        if self.remaining > 0 && self.applied_on_turn < current {
            self.remaining -= 1;
        }
    }
    fn active(self) -> bool {
        self.remaining > 0
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct CharacterState {
    dylan_mark: Timed,
    ricochet: Timed,
    exposed: [Timed; 2],
    critical: [Timed; 5],
    pub(super) amplification: u32,
    enhance: u32,
    meteor: u8,
    pub(super) extra: super::extended::Extra,
}

#[derive(Clone, Copy)]
pub(super) struct HitSet {
    pub targets: [usize; MAX_TEAM],
    pub lost: [i64; MAX_TEAM],
    pub critical: [bool; MAX_TEAM],
    pub len: usize,
    pub landed: bool,
}
impl Default for HitSet {
    fn default() -> Self {
        Self {
            targets: [0; MAX_TEAM],
            lost: [0; MAX_TEAM],
            critical: [false; MAX_TEAM],
            len: 0,
            landed: false,
        }
    }
}
impl HitSet {
    pub fn push(&mut self, target: usize, lost: i64, critical: bool) {
        self.targets[self.len] = target;
        self.lost[self.len] = lost;
        self.critical[self.len] = critical;
        self.len += 1;
    }
    pub fn is_empty(self) -> bool {
        self.len == 0
    }
}

impl Battle<'_, '_> {
    #[inline]
    fn timed_slot(&mut self, target: usize, kind: TimedKind) -> &mut Timed {
        let state = &mut self.character_state[target];
        match kind {
            TimedKind::DylanMark => &mut state.dylan_mark,
            TimedKind::Ricochet => &mut state.ricochet,
            TimedKind::Exposed(i) => &mut state.exposed[i],
            TimedKind::Critical(i) => &mut state.critical[i],
        }
    }

    #[cold]
    #[inline(never)]
    fn record_timed(
        &mut self,
        actor: usize,
        target: usize,
        kind: TimedKind,
        old: Timed,
        new: Timed,
        transition: &'static str,
    ) {
        let (mechanic, linked, tag, tick_at) = kind.names();
        let event = Event::TimedStatus {
            actor,
            source: usize::from(new.source),
            target,
            mechanic,
            parent: None,
            tag,
            transition,
            before: i64::from(old.remaining > 0),
            after: i64::from(new.remaining > 0),
            remaining: u32::from(new.remaining),
            tick_at,
        };
        emit(&mut self.trace, event);
        if let Some(mechanic) = linked {
            emit(
                &mut self.trace,
                Event::TimedStatus {
                    actor,
                    source: usize::from(new.source),
                    target,
                    mechanic,
                    parent: Some(kind.names().0),
                    tag: "effect.debuff",
                    transition,
                    before: i64::from(old.remaining > 0) * 125,
                    after: i64::from(new.remaining > 0) * 125,
                    remaining: u32::from(new.remaining),
                    tick_at,
                },
            );
        }
    }

    #[inline]
    fn set_timed(&mut self, source: usize, target: usize, kind: TimedKind) {
        let turn = self.units[target].turns;
        if self.trace.is_none() {
            self.timed_slot(target, kind).set(2, turn);
            return;
        }
        let slot = self.timed_slot(target, kind);
        let old = *slot;
        slot.set(2, turn);
        slot.source = source as u8;
        let new = *slot;
        self.record_timed(
            source,
            target,
            kind,
            old,
            new,
            if old.active() {
                "status.refreshed"
            } else {
                "status.applied"
            },
        );
    }

    #[inline]
    fn tick_timed(&mut self, target: usize, kind: TimedKind) {
        let turn = self.units[target].turns;
        let slot = self.timed_slot(target, kind);
        let old = *slot;
        slot.tick(turn);
        let new = *slot;
        if old.remaining != new.remaining {
            self.record_timed(
                target,
                target,
                kind,
                old,
                new,
                if new.active() {
                    "status.ticked"
                } else {
                    "status.expired"
                },
            );
        }
    }
    pub(super) fn effect(
        &mut self,
        source: usize,
        target: usize,
        effect: &'static str,
        value: i64,
    ) {
        emit(
            &mut self.trace,
            Event::CharacterEffect {
                source,
                target,
                effect,
                value,
            },
        );
    }

    /// Vulnerability in tenths of a percentage point.
    pub(super) fn vulnerability_tenths(&self, target: usize) -> i64 {
        let exposed = self.character_state[target]
            .exposed
            .iter()
            .filter(|t| t.active())
            .count() as i64
            * 125;
        // Residue is only applied by Phase 1 enemies to the allied side.
        if self.enemy_state.is_some() && target < self.prep.split {
            exposed + 10 * self.enemy_vulnerability(target)
        } else {
            exposed
        }
    }

    pub(super) fn critical_chance(&self, actor: usize) -> u16 {
        let stacks = self.character_state[actor]
            .critical
            .iter()
            .filter(|t| t.active())
            .count();
        let base = self.prep.units[actor].crit_quarters;
        let equipped = if self.rune_state.is_some() {
            self.rune_crit_chance(actor, base)
        } else {
            base
        };
        // Mesh increases the Critical Chance stat by 50% of its base value.
        // Add it to other stat increases, including Sharpness.
        let mesh = if self.character_state[actor].extra.mesh_crit > 0 {
            u32::from(base).div_ceil(2)
        } else { 0 };
        let shade = self.shade_bonus(actor);
        let boosted = ((u32::from(equipped) + mesh) * (100 + stacks as u32 * 10) + 50) / 100;
        ((boosted * (100 + shade) + 50) / 100).min(400) as u16
    }

    pub(super) fn character_ultimate_available(&self, actor: usize) -> bool {
        self.prep.characters[actor] != Character::Dawn
            || self
                .prep
                .range(self.prep.side(actor))
                .any(|i| i != actor && self.units[i].hp > 0)
    }

    pub(super) fn change_energy(&mut self, target: usize, amount: u32, source: usize) {
        let before = self.units[target].energy;
        let after = before.saturating_add(amount).min(self.energy_cost(target));
        self.units[target].energy = after;
        if before != after {
            emit(
                &mut self.trace,
                Event::ResourceChanged {
                    source,
                    target,
                    resource: "ultimate_energy",
                    before: i64::from(before),
                    after: i64::from(after),
                },
            );
        }
    }

    pub(super) fn energy(&mut self, actor: usize, amount: u32) {
        self.change_energy(actor, amount, actor);
    }

    pub(super) fn change_sp(&mut self, side: usize, delta: i64, source: usize) {
        let before = self.sp[side];
        let after = (i64::from(before) + delta).clamp(0, i64::from(self.sp_cap[side])) as u32;
        self.sp[side] = after;
        if before != after {
            emit(
                &mut self.trace,
                Event::ResourceChanged {
                    source,
                    target: source,
                    resource: "skill_points",
                    before: i64::from(before),
                    after: i64::from(after),
                },
            );
        }
    }


    pub(super) fn character_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        let s = &self.character_state[i];
        if s.amplification > 0 {
            out.insert((i, "basic.amplification"), (i64::from(s.amplification), 0));
        }
        if s.meteor > 0 {
            out.insert((i, "luna.meteor"), (i64::from(s.meteor), 0));
        }
        if s.enhance > 0 {
            out.insert((i, "soul.enhance_stacks"), (i64::from(s.enhance), 0));
        }
        if self.units[i].charges > 0 {
            out.insert(
                (
                    i,
                    if self.prep.characters[i] == Character::Soul {
                        "soul.follow_up_charges"
                    } else {
                        "combat.follow_up_charges"
                    },
                ),
                (i64::from(self.units[i].charges), 0),
            );
        }
    }

    // Rating decisions are made before resolving the selected action.
    pub(super) fn character_turn(&mut self, actor: usize) {
        let use_skill = self.rating_skill(actor);
        let character = self.prep.characters[actor];
        if self.trace.is_some() {
            let side = self.prep.side(actor);
            let free = (character == Character::Aurora
                && self.character_state[actor].extra.veil > 0)
                || (character == Character::Shade && self.character_state[actor].extra.prison > 0);
            let eligible = (free || self.sp[side] > 0)
                && (character != Character::Logan
                    || self.units[actor].hp
                        > rounded(i64::from(self.prep.units[actor].hp) * 20, 100))
                && (character != Character::Dawn
                    || self
                        .prep
                        .range(side)
                        .any(|i| i != actor && self.units[i].hp > 0));
            let skill = (use_skill && eligible) || (character == Character::Shade && free);
            emit(
                &mut self.trace,
                Event::ActionStarted {
                    source: actor,
                    mechanic: character.action_name(if skill { "skill" } else { "basic" }),
                },
            );
        }
        self.character_turn_selected(actor, use_skill);
        if self.trace.is_some() {
            emit(&mut self.trace, Event::ActionFinished);
        }
    }

    fn character_turn_selected(&mut self, actor: usize, use_skill: bool) {
        let side = self.prep.side(actor);
        let character = self.prep.characters[actor];
        if character.extended() {
            self.extended_turn(actor, use_skill);
            return;
        }
        if character == Character::Soul {
            let n = if use_skill {
                self.rating_enhances(actor)
            } else {
                0
            };
            self.change_sp(side, -i64::from(n), actor);
            self.status_grant(actor, actor, "soul.enhance_stacks", |b| {
                b.character_state[actor].enhance = n
            });
            if n > 0 {
                if self.rune_state.is_some() {
                    for _ in 0..n {
                        self.rune_skill_begin(actor);
                    }
                }
                self.energy(actor, n * 20);
                self.effect(actor, actor, "soul.enhance", i64::from(n));
                if self.rune_state.is_some() {
                    self.rune_skill_end(actor);
                }
            }
        } else if use_skill && self.sp[side] > 0 {
            match character {
                Character::Dawn => {
                    if let Some(target) = self.rating_ally(actor) {
                        self.change_sp(side, -1, actor);
                        if self.rune_state.is_some() {
                            self.rune_skill_begin(actor);
                        }
                        self.status_grant(actor, target, "basic.amplification", |b| {
                            b.character_state[target].amplification =
                                b.character_state[target].amplification.saturating_add(100);
                        });
                        self.effect(actor, target, "dawn.sponsor", 100);
                        self.energy(actor, 20);
                        self.change_sp(side, 1, actor);
                        if self.rune_state.is_some() {
                            self.rune_unity(actor);
                        }
                        return;
                    }
                }
                Character::Dylan => {
                    self.change_sp(side, -1, actor);
                    if self.rune_state.is_some() {
                        self.rune_skill_begin(actor);
                    }
                    let target = if self.prep.rating_profile.is_some() {
                        self.rating_target(actor, Shape::Single)
                    } else {
                        self.taunt_target(actor)
                            .or_else(|| self.random_living(1 - side, None))
                    };
                    if let Some(target) = target {
                        let quarters = if self.character_state[target].dylan_mark.active() {
                            4
                        } else {
                            8
                        };
                        let mut strike = match self.prep.units[actor].skill {
                            Ability::Strike(s) => s,
                            _ => strike(Damage::Physical, Shape::Single, 8),
                        };
                        strike.shape = Shape::Single;
                        self.character_attack(actor, strike, Some(target), quarters, 0, true);
                    }
                    self.energy(actor, 20);
                    return;
                }
                Character::Luna => {
                    self.change_sp(side, -1, actor);
                    if self.rune_state.is_some() {
                        self.rune_skill_begin(actor);
                    }
                    if let Ability::Strike(s) = self.prep.units[actor].skill {
                        let hits =
                            self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                        for &target in &hits.targets[..hits.len] {
                            if self.units[target].hp <= 0 {
                                continue;
                            }
                            let stacks = self.character_state[target].exposed;
                            if let Some(i) = stacks.iter().position(|t| !t.active()) {
                                self.set_timed(actor, target, TimedKind::Exposed(i));
                            } else {
                                for i in 0..stacks.len() {
                                    self.set_timed(actor, target, TimedKind::Exposed(i));
                                }
                            }
                            self.effect(actor, target, "luna.exposed", 125);
                        }
                    }
                    self.energy(actor, 20);
                    return;
                }
                _ => {}
            }
        }

        let Ability::Strike(mut basic) = self.prep.units[actor].basic else {
            return;
        };
        let mut quarters = u32::from(basic.quarters);
        let amp = if character == Character::Soul {
            let stacks = self.character_state[actor].enhance;
            quarters = quarters.saturating_mul(1 + stacks);
            basic.shape = if stacks < 3 {
                Shape::Single
            } else if stacks < 5 {
                Shape::Blast
            } else {
                Shape::Aoe
            };
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.character_state[actor].enhance = 0
            });
            let amp = self.character_state[actor].amplification;
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.character_state[actor].amplification = 0
            });
            amp
        } else {
            let amp = self.character_state[actor].amplification;
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.character_state[actor].amplification = 0
            });
            amp
        };
        let amp = amp
            + if self.rune_state.is_some() {
                self.rune_basic_amp(actor)
            } else {
                0
            };
        // Soul keeps single-target selection weights when Enhance changes the attack to a Blast.
        let targeting_shape = if character == Character::Soul && basic.shape == Shape::Blast {
            Shape::Single
        } else {
            basic.shape
        };
        let target = self.rating_target(actor, targeting_shape);
        let hits = self.character_attack(actor, basic, target, quarters, amp, true);
        if self.rune_state.is_some() {
            self.rune_basic_end(actor, hits);
        }
        if character == Character::Dylan {
            let stacks = self.character_state[actor].critical;
            let limit = 5;
            let stacks = &stacks[..limit];
            for (i, stack) in stacks.iter().enumerate().filter(|(_, t)| t.active()) {
                let _ = stack;
                self.set_timed(actor, actor, TimedKind::Critical(i));
            }
            if let Some(i) = stacks.iter().position(|t| !t.active()) {
                self.set_timed(actor, actor, TimedKind::Critical(i));
            } else if let Some((i, _)) = stacks.iter().enumerate().min_by_key(|(_, t)| t.remaining)
            {
                self.set_timed(actor, actor, TimedKind::Critical(i));
            }
            self.effect(actor, actor, "dylan.critical_boost", 10);
        }
        self.energy(actor, if character == Character::Dawn { 20 } else { 10 });
        self.change_sp(side, 1, actor);
    }

    pub(super) fn character_ultimate(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        match self.prep.characters[actor] {
            Character::Dawn => {
                if let Some(target) = self.rating_ally(actor) {
                    if self.adjust_progress(target, 400).is_none() {
                        self.timing_error = true;
                    }
                    self.change_energy(target, 20, actor);
                    self.change_sp(side, 3, actor);
                    self.effect(actor, target, "dawn.investment", 20);
                }
            }
            Character::Soul => {
                if let Ability::Strike(s) = self.prep.units[actor].ultimate {
                    self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                }
                self.status_grant(actor, actor, "soul.follow_up_charges", |b| {
                    b.units[actor].charges = 5;
                });
                self.effect(actor, actor, "soul.follow_up.refill", 5);
            }
            Character::Dylan => {
                if let Ability::Strike(s) = self.prep.units[actor].ultimate {
                    self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                }
                if self.units[actor].hp > 0 && self.adjust_progress(actor, 400).is_none() {
                    self.timing_error = true;
                }
            }
            Character::Luna => {
                self.status_grant(actor, actor, "luna.meteor", |b| {
                    b.character_state[actor].meteor = 3;
                });
                self.meteor_launch(actor);
            }
            c if c.extended() => self.extended_ultimate(actor),
            _ => unreachable!(),
        }
    }

    fn meteor_launch(&mut self, actor: usize) {
        if self.character_state[actor].meteor == 0 {
            return;
        }
        self.status_edit(actor, actor, "status.removed", None, |b| {
            b.character_state[actor].meteor -= 1
        });
        self.effect(
            actor,
            actor,
            "luna.meteor_shower.charge",
            i64::from(self.character_state[actor].meteor),
        );
        if let Ability::Strike(s) = self.prep.units[actor].ultimate {
            self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
        }
    }

    pub(super) fn has_character_marks(&self, target: usize) -> bool {
        let s = &self.character_state[target];
        s.dylan_mark.active() || s.ricochet.active() || s.exposed.iter().any(|t| t.active())
    }

    pub(super) fn clear_character_marks(&mut self, source: usize, target: usize) {
        for kind in [TimedKind::DylanMark, TimedKind::Ricochet, TimedKind::Exposed(0), TimedKind::Exposed(1)] {
            let slot = self.timed_slot(target, kind);
            let old = *slot;
            if old.active() {
                *slot = Timed::default();
                self.record_timed(source, target, kind, old, Timed { source: old.source, ..Timed::default() }, "status.removed");
            }
        }
    }

    pub(super) fn character_start_turn(&mut self, actor: usize) {
        if self.prep.characters[actor] == Character::Luna {
            self.meteor_launch(actor);
        }
    }

    pub(super) fn character_start_statuses(&mut self, actor: usize) {
        if self.trace.is_none() {
            let turn = self.units[actor].turns;
            let state = &mut self.character_state[actor];
            for effect in std::iter::once(&mut state.dylan_mark)
                .chain(std::iter::once(&mut state.ricochet))
                .chain(state.exposed.iter_mut())
            {
                effect.tick(turn);
            }
            return;
        }
        // Marks tick at the start of the target's turns.
        for kind in [
            TimedKind::DylanMark,
            TimedKind::Ricochet,
            TimedKind::Exposed(0),
            TimedKind::Exposed(1),
        ] {
            self.tick_timed(actor, kind);
        }
    }

    pub(super) fn character_finish_turn(&mut self, actor: usize) {
        if self.trace.is_none() {
            let turn = self.units[actor].turns;
            for effect in &mut self.character_state[actor].critical {
                effect.tick(turn);
            }
        } else {
            for i in 0..5 {
                self.tick_timed(actor, TimedKind::Critical(i));
            }
        }
        self.extended_finish(actor);
    }

    pub(super) fn derived_damage(
        &mut self,
        source: usize,
        target: usize,
        amount: i64,
        effect: &'static str,
        basis: super::DamageBasis,
    ) {
        self.derived_damage_critical(source, target, amount, effect, basis, false);
    }

    pub(super) fn derived_damage_critical(
        &mut self, source: usize, target: usize, amount: i64,
        effect: &'static str, basis: super::DamageBasis, critical: bool,
    ) {
        if self.units[target].hp <= 0 {
            return;
        }
        emit(
            &mut self.trace,
            Event::ActionStarted {
                source,
                mechanic: effect,
            },
        );
        let damage = rounded(amount * (1000 + self.vulnerability_tenths(target)), 1000);
        let damage = if self.enemy_state.is_some() {
            rounded(damage * (100 - self.enemy_fortified(target)), 100)
        } else {
            damage
        };
        let damage = if critical {
            if self.rune_state.is_some() {
                self.rune_critical_damage(source, damage)
            } else {
                rounded(damage * 3, 2)
            }
        } else { damage };
        let absorbed = self.units[target].shield.min(damage);
        let shield_before = self.units[target].shield;
        let hp_before = self.units[target].hp;
        self.units[target].shield -= absorbed;
        let lost = self.units[target].hp.min(damage - absorbed);
        self.units[target].hp -= lost;
        if self.units[target].hp == 0 {
            self.extended_death(target);
        }
        self.siphon(source, lost);
        emit(
            &mut self.trace,
            Event::DerivedDamage {
                source,
                target,
                effect,
                hp_lost: lost,
                hp_before,
                final_damage: damage,
                absorbed,
                basis: Some(basis),
                critical,
            },
        );
        self.trace_shield_change(source, target, shield_before, self.units[target].shield);
        if hp_before > 0 && self.units[target].hp == 0 {
            emit(
                &mut self.trace,
                Event::Knockout {
                    source,
                    target,
                    execute: false,
                    hp_before,
                },
            );
        }
        emit(&mut self.trace, Event::ActionFinished);
    }

    // One source attack resolves as a batch. Reactions use the original hit
    // targets and actual HP loss, and never recursively trigger one another.
    pub(super) fn character_attack(
        &mut self,
        actor: usize,
        strike: Strike,
        primary: Option<usize>,
        quarters: u32,
        amp: u32,
        reactions: bool,
    ) -> HitSet {
        emit(
            &mut self.trace,
            Event::ActionStarted {
                source: actor,
                mechanic: "attack.resolve",
            },
        );
        let hits = self.character_attack_inner(actor, strike, primary, quarters, amp, reactions);
        emit(&mut self.trace, Event::ActionFinished);
        hits
    }

    fn character_attack_inner(
        &mut self,
        actor: usize,
        strike: Strike,
        primary: Option<usize>,
        quarters: u32,
        amp: u32,
        reactions: bool,
    ) -> HitSet {
        let amp = amp + self.magical_amplification(actor, strike.damage);
        let hits = if self.prep.characters[actor] == Character::Aurora {
            // Aurora's attacks use a percentage of each target's maximum HP.
            // Here the strike value represents whole percent points.
            let mut hits = HitSet::default();
            let mut absorbed = [0; MAX_TEAM];
            let side = self.prep.side(actor);
            let count = self.prep.range(1 - side).filter(|&i| self.units[i].hp > 0).count();
            for target in self.prep.range(1 - side) {
                if self.units[target].hp <= 0 { continue; }
                let basis = i64::from(self.prep.units[target].hp);
                let raw = rounded(basis * i64::from(quarters), 100);
                let raw = rounded(raw * (100 + i64::from(amp)), 100);
                let raw = super::damage_share(raw, hits.len, count);
                let hp_before = self.units[target].hp;
                let shield_before = self.units[target].shield;
                self.derived_damage(actor, target, raw, "aurora.hp_attack",
                    super::DamageBasis {
                        source_amount: basis,
                        percent_quarters: quarters * 4,
                        pool: raw,
                    });
                let lost = hp_before - self.units[target].hp;
                absorbed[hits.len] = shield_before - self.units[target].shield;
                hits.push(target, lost, false);
                hits.landed |= lost + absorbed[hits.len - 1] > 0;
                if target < self.prep.split || self.prep.characters[target] != Character::Generic {
                    self.change_energy(target, 5, actor);
                }
            }
            if self.rune_state.is_some() {
                for (&target, &amount) in hits.targets[..hits.len].iter().zip(&absorbed) {
                    self.rune_reflect(actor, target, amount);
                }
            }
            hits
        } else {
            self.strike_hits(actor, strike, primary, quarters, amp)
        };
        let side = self.prep.side(actor);
        let character = self.prep.characters[actor];
        if character == Character::Dylan {
            for k in 0..hits.len {
                let target = hits.targets[k];
                if self.units[target].hp <= 0 {
                    continue;
                }
                if self.character_state[target].dylan_mark.active() {
                    let threshold = if hits.critical[k] { 15 } else { 10 };
                    if self.units[target].hp * 100
                        <= i64::from(self.prep.units[target].hp) * threshold
                    {
                        let lost = self.units[target].hp;
                        self.units[target].hp = 0;
                        self.extended_death(target);
                        emit(
                            &mut self.trace,
                            Event::Knockout {
                                source: actor,
                                target,
                                execute: true,
                                hp_before: lost,
                            },
                        );
                    }
                } else {
                    self.set_timed(actor, target, TimedKind::DylanMark);
                    self.effect(actor, target, "dylan.lethality.mark", 2);
                }
            }
        }
        if self.prep.characters[actor] != Character::Aurora {
            self.extended_after_attack(actor, hits);
        }
        if !reactions || hits.is_empty() {
            if self.rune_state.is_some() {
                self.rune_echo(actor, hits);
            }
            if character == Character::Luna {
                for &target in &hits.targets[..hits.len] {
                    if self.units[target].hp > 0 && !self.character_state[target].ricochet.active()
                    {
                        self.set_timed(actor, target, TimedKind::Ricochet);
                        self.effect(actor, target, "luna.ricochet.mark", 2);
                    }
                }
            }
            return hits;
        }
        self.ricochet_reaction(actor, hits);
        if character == Character::Luna {
            for &target in &hits.targets[..hits.len] {
                if self.units[target].hp > 0 && !self.character_state[target].ricochet.active() {
                    self.set_timed(actor, target, TimedKind::Ricochet);
                    self.effect(actor, target, "luna.ricochet.mark", 2);
                }
            }
        }
        if self.rune_state.is_some() {
            self.rune_echo(actor, hits);
        }
        for ally in self.prep.range(side) {
            if ally == actor || self.units[ally].hp <= 0 || self.units[ally].stunned > 0 {
                continue;
            }
            if self.prep.characters[ally] == Character::Soul && self.units[ally].charges > 0 {
                let mut targets = [0; MAX_TEAM];
                let mut count = 0;
                for &target in &hits.targets[..hits.len] {
                    if self.units[target].hp > 0 {
                        targets[count] = target;
                        count += 1;
                    }
                }
                if count == 0 {
                    continue;
                }
                self.status_edit(ally, ally, "status.removed", None, |b| {
                    b.units[ally].charges -= 1
                });
                emit(&mut self.trace, Event::FollowUp(ally));
                let follow = self::strike(
                    Damage::True,
                    if count == 1 {
                        Shape::Single
                    } else {
                        Shape::Aoe
                    },
                    1,
                );
                let follow_hits = self.resolve_targets(ally, follow, &targets[..count], 1, 0);
                self.extended_after_attack(ally, follow_hits);
                self.ricochet_reaction(ally, follow_hits);
                self.extended_reactions(ally, follow_hits);
            }
        }
        self.extended_reactions(actor, hits);
        hits
    }
    fn ricochet_reaction(&mut self, actor: usize, hits: HitSet) {
        let side = self.prep.side(actor);
        for ally in self.prep.range(side) {
            if self.prep.characters[ally] != Character::Luna || self.units[ally].hp <= 0 {
                continue;
            }
            let mut pool = 0;
            let mut marked_hit = false;
            for k in 0..hits.len {
                let target = hits.targets[k];
                marked_hit |= self.character_state[target].ricochet.active();
                pool += rounded(hits.lost[k] * 10, 100);
            }
            if marked_hit && pool > 0 {
                let source_amount = if self.trace.is_some() {
                    hits.lost[..hits.len].iter().sum()
                } else {
                    0
                };
                let mut targets = [0usize; MAX_TEAM];
                let mut count = 0;
                for target in self.prep.range(1 - side) {
                    if self.units[target].hp > 0 && self.character_state[target].ricochet.active() {
                        targets[count] = target;
                        count += 1;
                    }
                }
                for &target in &targets[..count] {
                    self.derived_damage(
                        ally,
                        target,
                        pool,
                        "luna.ricochet",
                        super::DamageBasis {
                            source_amount,
                            percent_quarters: 40,
                            pool,
                        },
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cleanse_removes_marks_and_exposed_but_preserves_critical_buffs() {
        let prep = setup(&[Character::Zero, Character::Dylan], &[Character::Luna]);
        let mut b = Battle::new(&prep, 0, None);
        b.set_timed(2, 1, TimedKind::DylanMark);
        b.set_timed(2, 1, TimedKind::Ricochet);
        b.set_timed(2, 1, TimedKind::Exposed(0));
        b.set_timed(2, 1, TimedKind::Critical(0));
        assert!(b.has_character_marks(1));
        b.cleanse(0, 1);
        assert!(!b.has_character_marks(1));
        assert!(b.character_state[1].critical[0].active());
    }

    #[test]
    fn current_roster_stats_and_basic_attacks() {
        use Character::*;
        use Damage::*;
        use Shape::*;
        let expected = [
            (Soul, 80, 20, 5, 5, 20, 10, True, Single, 3, 100),
            (Dawn, 64, 32, 3, 7, 32, 0, Magical, Single, 4, 80),
            (Dylan, 48, 28, 2, 2, 32, 16, Physical, Blast, 2, 100),
            (Luna, 112, 20, 3, 3, 28, 10, Mixed, Aoe, 3, 100),
            (Logan, 128, 12, 8, 8, 12, 0, Magical, Blast, 2, 100),
            (Lily, 80, 16, 3, 5, 32, 10, Magical, Aoe, 2, 90),
            (Tsunade, 112, 28, 7, 3, 4, 10, Physical, Single, 3, 100),
            (Angel, 96, 24, 3, 3, 28, 10, Magical, Single, 3, 100),
            (Aurora, 128, 0, 5, 5, 48, 0, True, Aoe, 1, 100),
            (Shade, 112, 20, 3, 3, 28, 10, Mixed, Aoe, 1, 120),
            (Zero, 80, 20, 3, 3, 32, 12, Magical, Aoe, 1, 80),
        ];
        for (character, hp, attack, pd, md, speed, crit, damage, shape, quarters, cost) in expected {
            let spec = character.spec().unwrap();
            assert_eq!(
                (spec.hp, spec.attack, spec.physical_defense, spec.magical_defense,
                 spec.speed, spec.crit_quarters, spec.ultimate_cost),
                (hp, attack, pd, md, speed, crit * 4, cost),
                "{character:?}"
            );
            assert!(matches!(spec.basic, Ability::Strike(s)
                if s.damage == damage && s.shape == shape && s.quarters == quarters),
                "{character:?}");
        }
    }

    #[test]
    fn current_roster_damage_skill_and_ultimate_specs() {
        use Character::*;
        use Damage::*;
        use Shape::*;
        let cases = [
            (Soul, None, Some((True, Aoe, 5))),
            (Dawn, None, None),
            (Dylan, Some((Physical, Single, 8)), Some((Physical, Aoe, 5))),
            (Luna, Some((Mixed, Aoe, 4)), Some((Mixed, Aoe, 2))),
            (Logan, None, Some((Magical, Aoe, 5))),
            (Lily, Some((Magical, Aoe, 3)), Some((Magical, Aoe, 5))),
            (Tsunade, Some((Physical, Blast, 4)), Some((Physical, Aoe, 5))),
            (Angel, None, None),
            (Aurora, None, Some((True, Aoe, 5))),
            (Shade, None, None),
            (Zero, None, Some((Magical, Aoe, 5))),
        ];
        for (character, skill, ultimate) in cases {
            let spec = character.spec().unwrap();
            for (ability, expected) in [(spec.skill, skill), (spec.ultimate, ultimate)] {
                if let Some((damage, shape, quarters)) = expected {
                    assert!(matches!(ability, Ability::Strike(s)
                        if s.damage == damage && s.shape == shape && s.quarters == quarters),
                        "{character:?}");
                }
            }
        }
    }
    use crate::{simulate, simulate_parallel, trace_battle, Prepared};

    fn setup(ours: &[Character], theirs: &[Character]) -> Prepared {
        let allies: Vec<_> = ours.iter().map(|c| c.spec().unwrap()).collect();
        let enemies: Vec<_> = theirs.iter().map(|c| c.spec().unwrap()).collect();
        let ids: Vec<_> = ours.iter().chain(theirs).copied().collect();
        Prepared::new(&allies, &enemies, 500)
            .unwrap()
            .with_characters(&ids)
            .unwrap()
    }

    #[test]
    fn dawn_resources_and_sponsor_are_separate_from_soul_enhance() {
        let prep = setup(&[Character::Soul, Character::Dawn], &[Character::Dylan]);
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.sp, [5, 3]);
        assert_eq!(b.sp_cap, [7, 5]);
        b.character_turn(1);
        assert_eq!(b.sp[0], 5);
        assert_eq!(b.character_state[0].amplification, 100);
        b.character_turn(0);
        assert_eq!(b.sp[0], 1);
        assert_eq!(b.character_state[0].amplification, 0);
        assert_eq!(b.character_state[0].enhance, 0);
    }

    #[test]
    fn exposed_stacks_independently_and_expires_on_target_turns() {
        let prep = setup(&[Character::Luna], &[Character::Dylan]);
        let mut b = Battle::new(&prep, 1, None);
        b.units[1].hp = 1000;
        b.sp[0] = 5;
        b.character_turn(0);
        assert_eq!(b.vulnerability_tenths(1), 125);
        b.units[1].turns = 1;
        b.character_start_statuses(1);
        b.character_turn(0);
        assert_eq!(b.vulnerability_tenths(1), 250);
        b.units[1].turns = 2;
        b.character_start_statuses(1);
        assert_eq!(b.vulnerability_tenths(1), 125);
        b.units[1].turns = 3;
        b.character_start_statuses(1);
        assert_eq!(b.vulnerability_tenths(1), 0);
    }

    #[test]
    fn dylan_marks_execute_and_relative_critical_boost() {
        let prep = setup(&[Character::Dylan], &[Character::Soul]);
        let mut b = Battle::new(&prep, 2, None);
        b.units[1].hp = 1000;
        let attack = strike(Damage::True, Shape::Single, 1);
        b.character_attack(0, attack, Some(1), 1, 0, true);
        assert!(b.character_state[1].dylan_mark.active());
        b.units[1].hp = 11;
        b.character_attack(0, attack, Some(1), 1, 0, true);
        assert_eq!(b.units[1].hp, 0);
        b.character_state[0].critical[0].set(2, 0);
        assert_eq!(b.critical_chance(0), 70);
        b.character_state[0].critical[1].set(2, 0);
        assert_eq!(b.critical_chance(0), 77);
        for _ in 0..6 {
            b.sp[0] = 0;
            b.units[1].hp = 10000;
            b.character_turn(0);
        }
        assert_eq!(b.character_state[0].critical.iter().filter(|t| t.active()).count(), 5);
        assert_eq!(b.critical_chance(0), 96);
    }

    #[test]
    fn ricochet_grants_ten_percent_per_hit_to_each_marked_enemy() {
        let prep = setup(&[Character::Luna], &[Character::Dylan, Character::Soul, Character::Logan]);
        let mut b = Battle::new(&prep, 0, None);
        for target in 1..=3 {
            b.units[target].hp = 1000;
            b.set_timed(0, target, TimedKind::Ricochet);
        }
        let mut hits = HitSet::default();
        for target in 1..=3 {
            hits.push(target, 100, false);
        }
        b.ricochet_reaction(0, hits);
        for target in 1..=3 {
            assert_eq!(b.units[target].hp, 970);
        }
    }

    #[test]
    fn luna_triggers_existing_ricochet_without_triggering_new_marks() {
        let prep = setup(&[Character::Luna], &[Character::Dylan]);
        let mut events = Vec::new();
        {
            let mut battle = Battle::new(&prep, 7, Some(&mut events));
            battle.units[1].hp = 1000;
            let attack = strike(Damage::True, Shape::Single, 4);
            battle.character_attack(0, attack, Some(1), 4, 0, true);
            assert!(!battle.trace.as_ref().unwrap().iter().any(|e| matches!(
                e,
                Event::DerivedDamage {
                    effect: "luna.ricochet",
                    ..
                }
            )));
            battle.character_attack(0, attack, Some(1), 4, 0, true);
        }
        assert!(events.iter().any(|e| matches!(
            e,
            Event::DerivedDamage {
                source: 0,
                target: 1,
                effect: "luna.ricochet",
                basis: Some(crate::DamageBasis { percent_quarters: 40, .. }),
                ..
            }
        )));
    }

    #[test]
    fn soul_follow_up_and_luna_ricochet_use_original_targets() {
        let prep = setup(
            &[Character::Soul, Character::Luna, Character::Dawn],
            &[Character::Dylan, Character::Soul],
        );
        let mut events = Vec::new();
        {
            let mut b = Battle::new(&prep, 3, Some(&mut events));
            b.units[3].hp = 1000;
            b.units[4].hp = 1000;
            b.character_attack(
                1,
                strike(Damage::True, Shape::Aoe, 4),
                None,
                4,
                0,
                true,
            );
            assert!(b.character_state[3].ricochet.active());
            assert!(b.character_state[4].ricochet.active());
            b.character_attack(
                2,
                strike(Damage::True, Shape::Aoe, 4),
                None,
                4,
                0,
                true,
            );
            assert_eq!(b.units[0].charges, 3);
        }
        assert!(events.iter().any(|e| matches!(
            e,
            Event::DerivedDamage {
                effect: "luna.ricochet",
                ..
            }
        )));
        assert!(events.iter().any(|e| matches!(
            e,
            Event::Damage {
                source: 0,
                target: 3,
                ..
            }
        )));
        assert!(events.iter().any(|e| matches!(
            e,
            Event::Damage {
                source: 0,
                target: 4,
                ..
            }
        )));
    }

    #[test]
    fn meteor_launches_once_per_turn_after_activation() {
        let prep = setup(&[Character::Luna], &[Character::Soul]);
        let mut b = Battle::new(&prep, 4, None);
        b.units[1].hp = 1000;
        b.character_ultimate(0);
        assert_eq!(b.character_state[0].meteor, 2);
        b.character_start_turn(0);
        assert_eq!(b.character_state[0].meteor, 1);
        b.character_start_turn(0);
        b.character_start_turn(0);
        assert_eq!(b.character_state[0].meteor, 0);
    }

    #[test]
    fn real_kits_agree_across_trace_and_worker_counts() {
        let prep = setup(
            &[
                Character::Soul,
                Character::Dawn,
                Character::Dylan,
                Character::Luna,
            ],
            &[
                Character::Luna,
                Character::Dylan,
                Character::Dawn,
                Character::Soul,
            ],
        );
        let seeds: Vec<_> = (0..500).collect();
        let serial = simulate_parallel(&prep, &seeds, 1);
        assert_eq!(serial, simulate_parallel(&prep, &seeds, 4));
        for (&seed, expected) in seeds.iter().zip(serial) {
            assert_eq!(simulate(&prep, seed), expected);
            assert_eq!(trace_battle(&prep, seed).0, expected);
        }
    }
}
