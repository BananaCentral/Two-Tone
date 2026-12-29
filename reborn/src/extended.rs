//! Shared effects and the remaining Phase 1 character kits.
use super::{emit, rounded, Ability, Battle, Character, Damage, Event, HitSet, Shape, Strike};

#[derive(Clone, Copy, Default)]
pub(super) struct Extra {
    pub(super) veil: u8,
    pub(super) dew: u8,
    pub(super) dew_turn: u32,
    pub(super) dew_members: u64,
    pub(super) serene_turn: Option<u32>,
    pub(super) autumn_attack: u8,
    pub(super) autumn_attack_turn: u32,
    pub(super) mode: u8,
    penetration: u8,
    penetration_turn: u32,
    hydration: u8,
    pub(super) hunter_fortified: u8,
    pub(super) hunter_fortified_turn: u32,
    pub(super) hunter_empowered: bool,
    pub(super) hunter_duality: u8,
    pub(super) hunter_duality_turn: u32,
    pub(super) hunter_crit: u8,
    pub(super) hunter_crit_turn: u32,
    pub(super) taunt_chance: u8,
    pub(super) field: u8,
    field_turn: u32,
    boost: [u8; 2],
    boost_turn: [u32; 2],
    siphon_boost: u8,
    siphon_turn: u32,
    magic_amp: u8,
    magic_turn: u32,
    pub(super) glow: u8,
    glow_turns: u8,
    glow_source: Option<usize>,
    pub(super) taunt: u8,
    pub(super) taunt_turn: u32,
    pub(super) taunt_source: Option<usize>,
}

#[derive(Clone, Copy)]
pub(super) struct Shred {
    target: usize,
    source: usize,
    magical: bool,
    percent: u8,
    remaining: u8,
    trace_token: u64,
}

impl Character {
    pub(super) fn extended(self) -> bool {
        matches!(
            self,
            Self::Logan | Self::Lily | Self::Tsunade | Self::Angel | Self::Aurora | Self::Shade | Self::Zero | Self::Autumn | Self::Hunter
        )
    }
}

impl Battle<'_, '_> {
    #[inline]
    fn trace_glow(&mut self, target: usize, old: Extra, new: Extra, transition: &'static str) {
        let status = if matches!(transition, "status.expired" | "status.removed") {
            old
        } else {
            new
        };
        let token = self.trace_tokens.as_ref().map_or(0, |t| t.glow[target]);
        if token == 0 {
            return;
        }
        emit(
            &mut self.trace,
            Event::StackStatus {
                token,
                actor: if matches!(transition, "status.ticked" | "status.expired") {
                    target
                } else {
                    status.glow_source.unwrap_or(target)
                },
                source: status.glow_source.unwrap_or(target),
                target,
                mechanic: "aurora.glow",
                tag: "effect.dot",
                transition,
                before: i64::from(old.glow),
                after: i64::from(new.glow),
                remaining: u32::from(new.glow_turns),
                value: 2,
                tick_at: "turn_start",
            },
        );
    }

    fn apply_glow(&mut self, target: usize, source: Option<usize>, stacks: u8, turns: u8) {
        if self.trace.is_none() {
            let dest = &mut self.character_state[target].extra;
            dest.glow = stacks;
            dest.glow_turns = turns;
            dest.glow_source = source;
            return;
        }
        let old = self.character_state[target].extra;
        let token = if old.glow > 0 && old.glow_source == source {
            self.trace_tokens.as_ref().unwrap().glow[target]
        } else {
            self.next_trace_status_token()
        };
        if old.glow > 0 && old.glow_source != source {
            let mut cleared = old;
            cleared.glow = 0;
            cleared.glow_turns = 0;
            self.trace_glow(target, old, cleared, "status.removed");
        }
        let dest = &mut self.character_state[target].extra;
        dest.glow = stacks;
        dest.glow_turns = turns;
        dest.glow_source = source;
        self.trace_tokens.as_mut().unwrap().glow[target] = token;
        let new = *dest;
        let mut before = old;
        if old.glow_source != source {
            before.glow = 0;
        }
        self.trace_glow(
            target,
            before,
            new,
            if before.glow == 0 {
                "status.applied"
            } else {
                "status.refreshed"
            },
        );
    }

    pub(super) fn extended_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        let s = &self.character_state[i].extra;
        for (name, value, duration) in [
            ("status.fortified", s.hunter_fortified, u32::from(s.hunter_fortified)),
            ("hunter.empowered", u8::from(s.hunter_empowered), 0),
            ("hunter.duality.damage", s.hunter_duality, u32::from(s.hunter_duality)),
            ("hunter.critical", s.hunter_crit, u32::from(s.hunter_crit)),
            ("hunter.critical_damage", s.hunter_crit, u32::from(s.hunter_crit)),
            ("aurora.veil", s.veil, 0),
            ("autumn.dew", s.dew, 0),
            ("autumn.attack", s.autumn_attack, u32::from(s.autumn_attack)),
            ("zero.screening_field", if self.prep.characters[i] == Character::Zero { s.field } else { 0 }, u32::from(s.field)),
            ("angel.hydration", s.hydration, u32::from(s.hydration)),
            ("angel.tidal_field", if self.prep.characters[i] == Character::Angel { s.field } else { 0 }, u32::from(s.field)),
            ("aurora.field", if self.prep.characters[i] == Character::Aurora { s.field } else { 0 }, u32::from(s.field)),
            ("lily.magic_amp", s.magic_amp, u32::from(s.magic_amp)),
            ("logan.siphon", s.siphon_boost, u32::from(s.siphon_boost)),
            ("shade.prism", if self.prep.characters[i] == Character::Shade { s.field } else { 0 }, u32::from(s.field)),
            (if s.taunt_source.is_some_and(|source| self.prep.characters[source] == Character::Hunter) {
                "hunter.taunt"
            } else { "logan.taunt" }, s.taunt, u32::from(s.taunt)),
            ("tsunade.penetration", s.penetration, u32::from(s.penetration)),
            ("tsunade.boost.1", s.boost[0], u32::from(s.boost[0])),
            ("tsunade.boost.2", s.boost[1], u32::from(s.boost[1])),
        ] {
            if value > 0 {
                out.insert((i, name), (i64::from(value), duration));
            }
        }
    }

    pub(super) fn extended_init(&mut self) {
        for i in 0..self.prep.units.len() {
            match self.prep.characters[i] {
                Character::Autumn => self.status_grant(i, i, "autumn.dew", |b| {
                    b.character_state[i].extra.dew = 5;
                }),
                Character::Zero if self.trace.is_some() => {
                    self.effect(i, i, "zero.filter", 50);
                }
                Character::Aurora => self.status_grant(i, i, "aurora.veil", |b| {
                    b.character_state[i].extra.veil = 5;
                }),
                Character::Tsunade if self.adjust_progress(i, 100).is_none() => {
                    self.timing_error = true;
                }
                _ => {}
            }
        }
    }

    pub(super) fn aurora_vulnerability(&self, target: usize) -> i64 {
        let extra = self.character_state[target].extra;
        match extra.glow_source {
            Some(source) if self.prep.characters[source] == Character::Aurora
                && self.units[source].hp > 0 && self.character_state[source].extra.field > 0 =>
                i64::from(extra.glow) * 30,
            _ => 0,
        }
    }

    pub(super) fn effective_attack(&self, actor: usize) -> i64 {
        if !self.prep.has_characters && self.enemy_state.is_none() {
            return i64::from(self.prep.units[actor].attack);
        }
        let bonus = self.enemy_attack_bonus(actor)
            + if self.character_state[actor].extra.autumn_attack > 0 { 20 } else { 0 }
            + self.character_state[actor]
                .extra
                .boost
                .iter()
                .filter(|&&n| n > 0)
                .count() as i64
                * 25;
        rounded(
            i64::from(self.prep.units[actor].attack) * (200 + 2 * bonus),
            200,
        )
    }

    #[inline]
    pub(super) fn shredded_defenses(&self, target: usize) -> super::Defenses {
        let mut spec = super::Defenses::from(self.prep.units[target]);
        if self.is_immune(target) || self.shreds.is_empty() {
            return spec;
        }
        let mut physical = 0;
        let mut magical = 0;
        for shred in &self.shreds {
            if shred.target == target {
                if shred.magical {
                    magical += i32::from(shred.percent);
                } else {
                    physical += i32::from(shred.percent);
                }
            }
        }
        // Round the remaining Defense after combining Shred sources.
        fn scale(base: i32, percent: i32) -> i32 {
            let n = i64::from(base) * i64::from(percent);
            (if n < 0 {
                -rounded(-n, 100)
            } else {
                rounded(n, 100)
            }) as i32
        }
        spec.physical_defense = scale(spec.physical_defense, 100 - physical);
        spec.magical_defense = scale(spec.magical_defense, 100 - magical);
        spec
    }

    #[inline]
    pub(super) fn effective_defense(&self, actor: usize, target: usize) -> super::Defenses {
        let mut spec = self.shredded_defenses(target);
        if self.prep.characters[actor] == Character::Lily {
            let n = i64::from(self.prep.units[target].magical_defense) * 50;
            let reduction = if n < 0 {
                -rounded(-n, 100)
            } else {
                rounded(n, 100)
            };
            spec.magical_defense -= reduction as i32;
        }
        if self.prep.characters[actor] == Character::Tsunade
            && self.character_state[actor].extra.penetration > 0
        {
            let base = i64::from(self.prep.units[target].physical_defense);
            let reduction = if base < 0 { -rounded(-base * 25, 100) } else { rounded(base * 25, 100) };
            spec.physical_defense -= reduction as i32;
        }
        spec
    }

    fn trace_shred(&mut self, shred: Shred, transition: &'static str) {
        if shred.trace_token == 0 {
            return;
        }
        emit(
            &mut self.trace,
            Event::StackStatus {
                token: shred.trace_token,
                actor: if transition == "status.applied" || transition == "status.refreshed" {
                    shred.source
                } else {
                    shred.target
                },
                source: shred.source,
                target: shred.target,
                mechanic: if shred.magical {
                    "status.magical_shred"
                } else {
                    "status.physical_shred"
                },
                tag: "effect.debuff",
                transition,
                before: if transition == "status.applied" {
                    0
                } else {
                    i64::from(shred.percent)
                },
                after: if matches!(transition, "status.expired" | "status.removed") {
                    0
                } else {
                    i64::from(shred.percent)
                },
                remaining: if transition == "status.removed" { 0 } else { u32::from(shred.remaining) },
                value: 2,
                tick_at: "turn_start",
            },
        );
    }

    pub(super) fn has_extended_debuffs(&self, target: usize) -> bool {
        self.character_state[target].extra.glow > 0
            || self.character_state[target].extra.taunt > 0
            || self.shreds.iter().any(|s| s.target == target)
    }

    pub(super) fn clear_extended_debuffs(&mut self, source: usize, target: usize) {
        for i in 0..self.shreds.len() {
            let shred = self.shreds[i];
            if shred.target == target {
                self.trace_shred(shred, "status.removed");
            }
        }
        self.shreds.retain(|s| s.target != target);
        let old = self.character_state[target].extra;
        if old.glow > 0 {
            self.character_state[target].extra.glow = 0;
            self.character_state[target].extra.glow_turns = 0;
            self.character_state[target].extra.glow_source = None;
            self.trace_glow(target, old, self.character_state[target].extra, "status.removed");
        }
        self.status_edit(source, target, "status.removed", None, |b| {
            b.character_state[target].extra.taunt = 0;
            b.character_state[target].extra.taunt_source = None;
        });
    }

    fn shred(&mut self, source: usize, target: usize, magical: bool) {
        self.shred_amount(source, target, magical, if self.prep.characters[source] == Character::Lily && magical { 50 } else { 25 });
    }

    fn shred_amount(&mut self, source: usize, target: usize, magical: bool, percent: u8) {
        if self.units[target].hp <= 0 || self.is_immune(target) {
            return;
        }
        if !magical {
            let count = self
                .shreds
                .iter()
                .filter(|s| s.source == source && s.target == target && !s.magical)
                .count();
            if count >= 2 {
                for i in 0..self.shreds.len() {
                    let s = &mut self.shreds[i];
                    if s.source == source && s.target == target && !s.magical {
                        s.remaining = 2;
                        let copy = *s;
                        self.trace_shred(copy, "status.refreshed");
                    }
                }
                return;
            }
        }
        let shred = Shred {
            target,
            source,
            magical,
            percent,
            remaining: 2,
            trace_token: self.next_trace_status_token(),
        };
        self.shreds.push(shred);
        self.trace_shred(shred, "status.applied");
        self.effect(
            source,
            target,
            if magical {
                "lily.magical_shred"
            } else {
                "tsunade.physical_shred"
            },
            i64::from(percent),
        );
    }

    pub(super) fn shade_bonus(&self, actor: usize) -> u32 {
        if !self.prep.has_characters {
            return 0;
        }
        self.prep
            .range(self.prep.side(actor))
            .filter(|&i| self.prep.characters[i] == Character::Shade && self.units[i].hp > 0)
            .count() as u32
            * 50
    }
    fn proc_roll(&mut self, actor: usize, chance: u32) -> bool {
        let chance = (chance * (100 + self.shade_bonus(actor)) + 50) / 100;
        self.rng.below(100) < u64::from(chance.min(100))
    }

    pub(super) fn taunt_target(&mut self, actor: usize) -> Option<usize> {
        if !self.prep.has_characters {
            return None;
        }
        let extra = self.character_state[actor].extra;
        let source = extra.taunt_source?;
        if extra.taunt > 0 && self.units[source].hp > 0 && self.proc_roll(source, if extra.taunt_chance > 0 { u32::from(extra.taunt_chance) } else { 25 }) {
            Some(source)
        } else {
            None
        }
    }

    pub(super) fn magical_amplification(&mut self, actor: usize, damage: Damage) -> u32 {
        if damage != Damage::Magical {
            return 0;
        }
        let extra = self.character_state[actor].extra;
        if extra.magic_amp > 0 { 50 } else { 0 }
    }

    pub(super) fn heal(&mut self, source: usize, target: usize, amount: i64) {
        if self.units[target].hp <= 0 {
            return;
        }
        let cap = i64::from(self.prep.units[target].hp)
            * if self.prep.characters[target] == Character::Hunter { 2 } else { 1 };
        let actual = amount.min((cap - self.units[target].hp).max(0));
        let before = self.units[target].hp;
        self.units[target].hp += actual;
        emit(
            &mut self.trace,
            Event::Heal {
                source,
                target,
                requested: amount,
                amount: actual,
                before,
            },
        );
    }

    pub(super) fn siphon(&mut self, actor: usize, lost: i64) {
        if !self.prep.has_characters || self.units[actor].hp <= 0 {
            return;
        }
        for i in self.prep.range(self.prep.side(actor)) {
            if self.prep.characters[i] == Character::Logan {
                let percent = if self.character_state[actor].extra.siphon_boost > 0 { 15 } else { 10 };
                self.heal(i, actor, rounded(lost * percent, 100));
            }
        }
    }

    pub(super) fn extended_start(&mut self, actor: usize) {
        if self.trace.is_none() {
            for s in &mut self.shreds {
                if s.target == actor && s.remaining > 0 {
                    s.remaining -= 1;
                }
            }
        } else {
            for i in 0..self.shreds.len() {
                let s = &mut self.shreds[i];
                if s.target == actor && s.remaining > 0 {
                    s.remaining -= 1;
                    let copy = *s;
                    self.trace_shred(
                        copy,
                        if copy.remaining == 0 {
                            "status.expired"
                        } else {
                            "status.ticked"
                        },
                    );
                }
            }
        }
        self.shreds.retain(|s| s.remaining > 0);
        let extra = &mut self.character_state[actor].extra;
        let glow = extra.glow;
        let source = extra.glow_source;
        if glow > 0 && extra.glow_turns > 0 {
            if self.trace.is_some() {
                let snapshot = *extra;
                self.trace_glow(actor, snapshot, snapshot, "status.ticked");
            }
            let damage = rounded(i64::from(self.prep.units[actor].hp) * i64::from(glow), 100);
            if let Some(source) = source {
                self.derived_damage(
                    source,
                    actor,
                    damage,
                    "aurora.radiant_glow",
                    super::DamageBasis {
                        source_amount: i64::from(self.prep.units[actor].hp),
                        percent_quarters: u32::from(glow) * 4,
                        pool: damage,
                    },
                );
            }
            if self.units[actor].hp == 0 {
                return;
            }
            self.character_state[actor].extra.glow_turns -= 1;
            if self.character_state[actor].extra.glow_turns == 0 {
                let old = self.character_state[actor].extra;
                self.character_state[actor].extra.glow = 0;
                self.character_state[actor].extra.glow_source = None;
                let new = self.character_state[actor].extra;
                self.trace_glow(actor, old, new, "status.expired");
            }
        }
        if self.prep.characters[actor] == Character::Angel {
            let percent = if self.character_state[actor].extra.hydration > 0 {
                self.status_edit(actor, actor, "status.ticked", None, |b| {
                    b.character_state[actor].extra.hydration -= 1
                });
                10
            } else {
                5
            };
            self.heal(
                actor,
                actor,
                rounded(i64::from(self.prep.units[actor].hp) * percent, 100),
            );
        }
    }

    pub(super) fn extended_death(&mut self, target: usize) {
        self.status_edit(target, target, "status.removed", None, |b| {
            b.character_state[target].extra.field = 0
        });
        for i in 0..self.prep.units.len() {
            if self.character_state[i].extra.taunt_source == Some(target) {
                self.status_edit(target, i, "status.removed", None, |b| {
                    b.character_state[i].extra.taunt = 0;
                    b.character_state[i].extra.taunt_source = None;
                });
            }
        }
        // Cosmic Veil transfers DoTs only while an Aurora is alive.
        if !(0..self.prep.units.len()).any(|i|
            self.prep.characters[i] == Character::Aurora && self.units[i].hp > 0)
        {
            return;
        }
        let range = self.prep.range(self.prep.side(target));
        let start = target - range.start;
        let Some(next) = (1..range.len())
            .map(|offset| range.start + (start + offset) % range.len())
            .find(|&i| self.units[i].hp > 0) else { return; };
        let extra = self.character_state[target].extra;
        if extra.glow > 0 {
            self.character_state[target].extra.glow = 0;
            self.character_state[target].extra.glow_turns = 0;
            self.character_state[target].extra.glow_source = None;
            let cleared = self.character_state[target].extra;
            self.trace_glow(target, extra, cleared, "status.removed");
            let dest = self.character_state[next].extra;
            self.apply_glow(
                next, extra.glow_source,
                (dest.glow + extra.glow.div_ceil(2))
                    .min(self.dot_cap(extra.glow_source.unwrap_or(next), 10).max(dest.glow)),
                dest.glow_turns.max(extra.glow_turns),
            );
        }
        self.transfer_corrosion(target, next);
        self.transfer_bleed(target, next);
    }

    pub(super) fn extended_finish(&mut self, actor: usize) {
        self.status_edit(actor, actor, "status.ticked", None, |b| {
            let turn = b.units[actor].turns;
            let extra = &mut b.character_state[actor].extra;
            if extra.hunter_fortified_turn < turn {
                extra.hunter_fortified = extra.hunter_fortified.saturating_sub(1);
            }
            if extra.hunter_duality_turn < turn {
                extra.hunter_duality = extra.hunter_duality.saturating_sub(1);
            }
            if extra.hunter_crit_turn < turn {
                extra.hunter_crit = extra.hunter_crit.saturating_sub(1);
            }
            if extra.autumn_attack_turn < turn {
                extra.autumn_attack = extra.autumn_attack.saturating_sub(1);
            }
            if extra.penetration_turn < turn {
                extra.penetration = extra.penetration.saturating_sub(1);
            }
            if extra.field_turn < turn {
                extra.field = extra.field.saturating_sub(1);
            }
            if extra.siphon_turn < turn {
                extra.siphon_boost = extra.siphon_boost.saturating_sub(1);
            }
            if extra.magic_turn < turn {
                extra.magic_amp = extra.magic_amp.saturating_sub(1);
            }
            if extra.taunt_turn < turn {
                extra.taunt = extra.taunt.saturating_sub(1);
            }
            if extra.taunt == 0 {
                extra.taunt_source = None;
                extra.taunt_chance = 0;
            }
            for i in 0..2 {
                if extra.boost_turn[i] < turn {
                    extra.boost[i] = extra.boost[i].saturating_sub(1);
                }
            }
        });
    }

    pub(super) fn extended_after_attack(&mut self, actor: usize, hits: HitSet) {
        if !self.prep.has_characters || hits.is_empty() {
            return;
        }
        self.siphon(actor, hits.lost[..hits.len].iter().sum());
    }

    pub(super) fn extended_reactions(&mut self, actor: usize, hits: HitSet) {
        if !self.prep.has_characters || hits.is_empty() {
            return;
        }
        if self.prep.characters[actor] == Character::Tsunade
            && self.adjust_progress(actor, 80).is_none()
        {
            self.timing_error = true;
        }
        for &target in &hits.targets[..hits.len] {
            if self.prep.characters[target] == Character::Tsunade
                && self.units[target].hp > 0
                && self.adjust_progress(target, 40).is_none()
            {
                self.timing_error = true;
            }
        }

    }

    pub(super) fn extended_basic(&mut self, actor: usize) {
        if self.prep.characters[actor] == Character::Autumn
            && self.character_state[actor].extra.serene_turn
                .is_some_and(|turn| turn.checked_add(1) == Some(self.units[actor].turns))
        {
            self.autumn_empowered_basic(actor);
            return;
        }
        let side = self.prep.side(actor);
        if let Ability::Strike(s) = self.prep.units[actor].basic {
            let amp = self.character_state[actor].amplification
                + if self.rune_state.is_some() {
                    self.rune_basic_amp(actor)
                } else {
                    0
                };
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.character_state[actor].amplification = 0
            });
            let target = self.rating_target(actor, s.shape);
            let hits = self.character_attack(actor, s, target, u32::from(s.quarters), amp, true);
            if self.rune_state.is_some() {
                self.rune_basic_end(actor, hits);
            }
            if self.prep.characters[actor] == Character::Zero {
                for &t in &hits.targets[..hits.len] {
                    self.apply_corrosion(actor, t, 1);
                }
            }
            if self.prep.characters[actor] == Character::Aurora {
                for &t in &hits.targets[..hits.len] {
                    if self.units[t].hp > 0 && self.speed_effect(actor, t, -80, 2).is_none() {
                        self.timing_error = true;
                    }
                }
            }
            match self.prep.characters[actor] {
                Character::Tsunade if hits.len > 0 => {
                    if self.proc_roll(actor, 25) {
                        self.status_grant(actor, actor, "tsunade.penetration", |b| {
                            let turn = b.units[actor].turns;
                            let extra = &mut b.character_state[actor].extra;
                            extra.penetration = 2;
                            extra.penetration_turn = turn;
                        });
                    }
                }
                Character::Shade if self.proc_roll(actor, 20) => {
                    for t in &hits.targets[..hits.len] {
                        if self.units[*t].hp > 0 && self.adjust_progress(*t, -100).is_none() {
                            self.timing_error = true;
                        }
                    }
                }
                _ => {}
            }
        }
        self.change_sp(side, 1, actor);
        self.energy(actor, if self.prep.characters[actor] == Character::Angel { 20 } else { 10 });
    }

    pub(super) fn shade_eclipse(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        self.change_sp(side, -1, actor);
        if self.rune_state.is_some() {
            self.rune_skill_begin(actor);
        }
        let amount = rounded(i64::from(self.prep.units[actor].hp) * 10, 100);
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 {
                self.heal(actor, i, amount);
            }
        }
        self.energy(actor, 20);
        if self.rune_state.is_some() {
            self.rune_skill_end(actor);
        }
    }

    pub(super) fn extended_turn(&mut self, actor: usize, use_skill: bool) {
        let side = self.prep.side(actor);
        let character = self.prep.characters[actor];
        let extra = self.character_state[actor].extra;
        match character {
            Character::Hunter if use_skill && self.sp[side] > 0 => {
                self.hunter_duality(actor);
                return;
            }
            Character::Hunter => {
                self.hunter_basic(actor);
                return;
            }
            Character::Autumn if use_skill && self.sp[side] > 0 => {
                self.autumn_serene_grace(actor);
                return;
            }
            Character::Zero if use_skill && self.sp[side] > 0 => {
                self.change_sp(side, -1, actor);
                if self.rune_state.is_some() {
                    self.rune_skill_begin(actor);
                }
                if let Ability::Strike(s) = self.prep.units[actor].skill {
                    let hits = self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                    for &t in &hits.targets[..hits.len] {
                        self.apply_corrosion(actor, t, 1);
                    }
                }
                self.energy(actor, 20);
                return;
            }
            Character::Logan if use_skill && self.sp[side] > 0 => {
                let cost = rounded(i64::from(self.prep.units[actor].hp) * 20, 100);
                if self.units[actor].hp > cost {
                    self.change_sp(side, -1, actor);
                    if self.rune_state.is_some() {
                        self.rune_skill_begin(actor);
                    }
                    self.units[actor].hp -= cost;
                    for i in self.prep.range(side) {
                        if self.units[i].hp > 0 {
                            self.gain_shield(actor, i, cost);
                        }
                    }
                    if self.rune_state.is_some()
                        && self
                            .prep
                            .range(side)
                            .any(|i| i != actor && self.units[i].hp > 0)
                    {
                        self.rune_unity(actor);
                    }
                    return;
                }
            }
            Character::Lily | Character::Tsunade | Character::Angel
                if use_skill && (self.sp[side] > 0 || (character == Character::Angel && extra.mode == 1)) =>
            {
                if character != Character::Angel || extra.mode == 0 {
                    self.change_sp(side, -1, actor);
                }
                if self.rune_state.is_some() {
                    self.rune_skill_begin(actor);
                }
                let s = if character == Character::Angel {
                    match extra.mode {
                        0 => Strike { damage: Damage::Magical, shape: Shape::Blast, quarters: 6 },
                        _ => Strike { damage: Damage::Magical, shape: Shape::Aoe, quarters: 8 },
                    }
                } else if let Ability::Strike(s) = self.prep.units[actor].skill {
                    s
                } else {
                    return;
                };
                let target = self.rating_target(actor, s.shape);
                let hits = self.character_attack(actor, s, target, u32::from(s.quarters), 0, true);
                if character == Character::Lily {
                    for t in &hits.targets[..hits.len] {
                        self.shred(actor, *t, true);
                    }
                } else if character == Character::Tsunade && self.proc_roll(actor, 25) {
                    for t in &hits.targets[..hits.len] {
                        self.shred(actor, *t, false);
                    }
                } else if character == Character::Angel {
                    self.character_state[actor].extra.mode = (extra.mode + 1) % 2;
                }
                self.energy(actor, 20);
                return;
            }
            Character::Aurora if use_skill && (extra.veil > 0 || self.sp[side] > 0) => {
                if self.rune_state.is_some() {
                    self.rune_skill_begin(actor);
                }
                if extra.veil > 0 {
                    self.status_edit(actor, actor, "status.removed", None, |b| {
                        b.character_state[actor].extra.veil -= 1
                    });
                } else {
                    self.change_sp(side, -1, actor);
                }
                self.character_attack(actor, Strike { damage: Damage::True, shape: Shape::Aoe, quarters: 10 }, None, 10, 0, true);
                for t in self.prep.range(1 - side) {
                    if self.units[t].hp > 0 {
                        let old = self.character_state[t].extra.glow;
                        let stacks = (old + self.dot_stacks(t, 1)).min(self.dot_cap(actor, 10).max(old));
                        self.apply_glow(t, Some(actor), stacks, 2);
                    }
                }
                self.energy(actor, 20);
                return;
            }
            Character::Shade if use_skill && self.sp[side] > 0 => {
                self.shade_eclipse(actor);
                return;
            }
            _ => {}
        }
        self.extended_basic(actor);
    }

    pub(super) fn extended_ultimate(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        let character = self.prep.characters[actor];
        match character {
            Character::Hunter => self.hunter_battle_cry(actor),
            Character::Autumn => self.autumn_rally(actor),
            Character::Zero => {
                if let Ability::Strike(s) = self.prep.units[actor].ultimate {
                    let hits = self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                    for &t in &hits.targets[..hits.len] {
                        self.apply_corrosion(actor, t, 1);
                    }
                }
                self.status_grant(actor, actor, "zero.screening_field", |b| {
                    b.character_state[actor].extra.field = 2;
                    b.character_state[actor].extra.field_turn = b.units[actor].turns;
                });
            }
            Character::Logan | Character::Lily | Character::Tsunade => {
                if let Ability::Strike(s) = self.prep.units[actor].ultimate {
                    self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                }
                match character {
                    Character::Logan => {
                        for i in self.prep.range(side) {
                            if self.units[i].hp > 0 {
                                self.status_grant(actor, i, "logan.siphon", |b| {
                                    b.character_state[i].extra.siphon_boost = 2;
                                    b.character_state[i].extra.siphon_turn = b.units[i].turns;
                                });
                            }
                        }
                        for t in self.prep.range(1 - side) {
                            if self.units[t].hp > 0 && !self.is_immune(t) {
                                self.status_grant(actor, t, "logan.taunt", |b| {
                                    b.character_state[t].extra.taunt = 2;
                                    b.character_state[t].extra.taunt_turn = b.units[t].turns;
                                    b.character_state[t].extra.taunt_source = Some(actor);
                                    b.character_state[t].extra.taunt_chance = 25;
                                });
                            }
                        }
                    }
                    Character::Lily => {
                        for i in self.prep.range(side) {
                            if self.units[i].hp > 0 {
                                self.status_grant(actor, i, "lily.magic_amp", |b| {
                                    b.character_state[i].extra.magic_amp = 2;
                                    b.character_state[i].extra.magic_turn = b.units[i].turns;
                                });
                            }
                        }
                    }
                    Character::Tsunade if self.proc_roll(actor, 25) => {
                        self.status_grant(actor, actor, "tsunade.boost.1", |b| {
                            let extra = &mut b.character_state[actor].extra;
                            extra.boost[0] = 2;
                            extra.boost_turn[0] = b.units[actor].turns;
                        });
                    }
                    _ => {}
                }
            }
            Character::Angel => {
                self.status_grant(actor, actor, "angel.hydration", |b| {
                    b.character_state[actor].extra.hydration = 2;
                });
                self.status_grant(actor, actor, "angel.tidal_field", |b| {
                    b.character_state[actor].extra.field = 2;
                    b.character_state[actor].extra.field_turn = b.units[actor].turns;
                });
            }
            Character::Aurora => {
                if let Ability::Strike(s) = self.prep.units[actor].ultimate {
                    self.character_attack(actor, s, None, u32::from(s.quarters), 0, true);
                }
                self.status_grant(actor, actor, "aurora.veil", |b| {
                    b.character_state[actor].extra.veil = 5;
                });
                self.status_grant(actor, actor, "aurora.field", |b| {
                    b.character_state[actor].extra.field = 2;
                    b.character_state[actor].extra.field_turn = b.units[actor].turns;
                });

            }
            Character::Shade => {
                self.status_grant(actor, actor, "shade.prism", |b| {
                    b.character_state[actor].extra.field = 2;
                    b.character_state[actor].extra.field_turn = b.units[actor].turns;
                });
                for i in self.prep.range(side) {
                    if self.units[i].hp > 0 {
                        if self.speed_effect(actor, i, 200, 2).is_none() {
                            self.timing_error = true;
                        }
                        self.change_energy(i, 20, actor);
                    }
                }
            }
            _ => unreachable!(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{simulate, simulate_parallel, trace_battle, Outcome, Prepared};

    fn setup(allies: &[Character], enemies: &[Character]) -> Prepared {
        let a: Vec<_> = allies.iter().map(|c| c.spec().unwrap()).collect();
        let e: Vec<_> = enemies.iter().map(|c| c.spec().unwrap()).collect();
        let ids: Vec<_> = allies.iter().chain(enemies).copied().collect();
        Prepared::new(&a, &e, 500)
            .unwrap()
            .with_characters(&ids)
            .unwrap()
    }

    #[test]
    fn aurora_attacks_scale_with_each_target_hp_and_cannot_crit() {
        let mut aurora = Character::Aurora.spec().unwrap();
        aurora.crit_quarters = 400;
        let mut small = crate::reference_unit();
        small.hp = 100;
        let mut large = small;
        large.hp = 400;
        let prep = Prepared::new(&[aurora], &[small, large], 100).unwrap()
            .with_characters(&[Character::Aurora, Character::Generic, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        let initial_energy = b.units[0].energy;
        b.extended_basic(0);
        assert_eq!((b.units[1].hp, b.units[2].hp), (99, 395));
        assert_eq!(b.units[0].energy, initial_energy + 10);
        b.extended_ultimate(0);
        assert_eq!((b.units[1].hp, b.units[2].hp), (94, 375));
    }

    #[test]
    fn aurora_fractional_damage_and_veil_refresh() {
        let mut enemy = crate::reference_unit();
        enemy.hp = 10_000;
        let prep = Prepared::new(&[Character::Aurora.spec().unwrap()], &[enemy], 100)
            .unwrap().with_characters(&[Character::Aurora, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.character_state[0].extra.veil, 5);
        b.extended_basic(0);
        assert_eq!(b.units[1].hp, 9875);
        b.extended_turn(0, true);
        assert_eq!(b.units[1].hp, 9625);
        assert_eq!(b.character_state[0].extra.veil, 4);
        b.character_ultimate(0);
        assert_eq!(b.units[1].hp, 9125);
        assert_eq!(b.character_state[0].extra.veil, 5);
    }

    #[test]
    fn angel_second_pressure_jet_is_free() {
        let prep = setup(&[Character::Angel], &[Character::Logan]);
        let mut b = Battle::new(&prep, 0, None);
        b.sp[0] = 1;
        let initial_energy = b.units[0].energy;
        b.extended_turn(0, true);
        assert_eq!((b.sp[0], b.character_state[0].extra.mode), (0, 1));
        b.extended_turn(0, true);
        assert_eq!((b.sp[0], b.character_state[0].extra.mode), (0, 0));
        b.extended_basic(0);
        assert_eq!(b.units[0].energy, initial_energy + 60);
    }

    #[test]
    fn aurora_basic_slows_and_refreshes() {
        let mut enemy = crate::reference_unit();
        enemy.hp = 10000;
        let prep = Prepared::new(&[Character::Aurora.spec().unwrap()], &[enemy], 100)
            .unwrap().with_characters(&[Character::Aurora, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.extended_basic(0);
        assert_eq!(b.speed_effects.len(), 1);
        assert_eq!(b.speed_effects[0].percent_quarters, -80);
        assert_eq!(b.speed_effects[0].remaining, 2);
        b.extended_basic(0);
        assert_eq!(b.speed_effects.len(), 1);
    }

    #[test]
    fn aurora_skill_deals_hp_damage_and_applies_glow() {
        let mut enemy = crate::reference_unit();
        enemy.hp = 1000;
        let prep = Prepared::new(&[Character::Aurora.spec().unwrap()], &[enemy], 100).unwrap()
            .with_characters(&[Character::Aurora, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        let energy = b.units[0].energy;
        b.extended_turn(0, true);
        assert_eq!(b.units[1].hp, 975);
        assert_eq!(b.character_state[1].extra.glow, 1);
        assert_eq!(b.character_state[1].extra.glow_turns, 2);
        assert_eq!(b.character_state[0].extra.veil, 4);
        assert_eq!(b.units[0].energy, energy + 20);
    }

    #[test]
    fn cleanse_removes_glow_and_shred_without_transferring_stacks() {
        let prep = setup(&[Character::Zero, Character::Aurora], &[Character::Lily]);
        let mut b = Battle::new(&prep, 0, None);
        b.apply_glow(1, Some(2), 4, 2);
        b.shred(2, 1, true);
        b.shred(2, 1, false);
        b.cleanse(0, 1);
        assert_eq!(b.character_state[1].extra.glow, 0);
        assert!(b.shreds.is_empty());
        assert_eq!(b.character_state[0].extra.glow, 0);
    }

    #[test]
    fn logan_drain_shields_siphon_and_taunt() {
        let prep = setup(&[Character::Logan, Character::Lily], &[Character::Dylan]);
        let mut b = Battle::new(&prep, 0, None);
        b.extended_turn(0, true);
        assert_eq!(b.units[0].hp, 102);
        assert_eq!(b.units[0].shield, 26);
        assert_eq!(b.units[1].shield, 26);
        b.siphon(0, 100);
        assert_eq!(b.units[0].hp, 112);
        b.character_ultimate(0);
        assert_eq!(b.character_state[2].extra.taunt, 2);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[2], 1);
        b.units[0].hp = 100;
        b.siphon(0, 100);
        assert_eq!(b.units[0].hp, 115);
        b.units[0].hp = 0;
        assert_eq!(b.taunt_target(2), None);
    }

    #[test]
    fn logan_attacks_apply_bleed_even_through_immunity() {
        let prep = setup(&[Character::Logan, Character::Lily], &[Character::Dylan, Character::Soul]);
        let mut b = Battle::new(&prep, 0, None);
        b.units[2].immunity = 2;
        b.units[3].immunity = 2;
        b.character_ultimate(0);
        let state = b.enemy_state.as_ref().unwrap();
        assert_eq!((state.bleed[2], state.bleed[3]), (1, 1));
        assert_eq!(b.character_state[2].extra.taunt, 0);
        assert_eq!(b.character_state[3].extra.taunt, 0);
        b.enemy_start(2);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[2], 0);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[3], 1);
    }

    #[test]
    fn logan_basic_bleeds_and_siphon_boost_expires() {
        let prep = setup(&[Character::Logan, Character::Lily], &[Character::Dylan, Character::Soul]);
        let mut b = Battle::new(&prep, 0, None);
        b.extended_basic(0);
        let state = b.enemy_state.as_ref().unwrap();
        assert_eq!((state.bleed[2], state.bleed[3]), (1, 1));
        b.units[1].hp = 20;
        b.siphon(1, 100);
        assert_eq!(b.units[1].hp, 30);
        b.character_ultimate(0);
        b.units[1].hp = 20;
        b.siphon(1, 100);
        assert_eq!(b.units[1].hp, 35);
        b.units[1].turns += 1;
        b.extended_finish(1);
        b.units[1].turns += 1;
        b.extended_finish(1);
        b.units[0].hp = 0;
        b.siphon(1, 100);
        assert_eq!(b.units[1].hp, 45);
    }

    #[test]
    fn shade_increases_logan_taunt_targeting_chance() {
        let prep = setup(&[Character::Logan, Character::Shade], &[Character::Dylan]);
        let mut battle = Battle::new(&prep, 41, None);
        battle.character_ultimate(0);
        let boosted = (0..10_000).filter(|_| battle.taunt_target(2) == Some(0)).count();
        battle.units[1].hp = 0;
        let normal = (0..10_000).filter(|_| battle.taunt_target(2) == Some(0)).count();
        assert!((3600..4000).contains(&boosted), "{boosted}");
        assert!((2300..2700).contains(&normal), "{normal}");
    }


    #[test]
    fn lily_penetration_and_shred_use_original_defense() {
        let mut enemy = Character::Soul.spec().unwrap();
        enemy.magical_defense = 20;
        let lily = Character::Lily.spec().unwrap();
        let prep = Prepared::new(&[lily, Character::Dawn.spec().unwrap()], &[enemy], 100)
            .unwrap()
            .with_characters(&[Character::Lily, Character::Dawn, Character::Soul])
            .unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.shred(0, 2, true);
        assert_eq!(b.effective_defense(0, 2).magical_defense, 0);
        assert_eq!(b.effective_defense(1, 2).magical_defense, 10);
        b.extended_start(2);
        b.extended_start(2);
        assert_eq!(b.effective_defense(1, 2).magical_defense, 20);
        b.character_ultimate(0);
        assert_eq!(b.magical_amplification(1, Damage::Physical), 0);
        assert_eq!(b.magical_amplification(1, Damage::Magical), 50);
        assert_eq!(b.magical_amplification(1, Damage::Magical), 50);
        b.units[1].turns += 1;
        b.extended_finish(1);
        assert_eq!(b.magical_amplification(1, Damage::Magical), 50);
        b.units[1].turns += 1;
        b.extended_finish(1);
        assert_eq!(b.magical_amplification(1, Damage::Magical), 0);
    }

    #[test]
    fn tsunade_penetration_and_attack_boost() {
        let prep = setup(&[Character::Tsunade], &[Character::Soul]);
        let mut b = Battle::new(&prep, 0, None);
        b.character_state[0].extra.penetration = 2;
        assert_eq!(b.effective_defense(0, 1).physical_defense, 4);
        b.character_state[0].extra.boost[0] = 2;
        assert_eq!(b.effective_attack(0), 35);
    }

    #[test]
    fn tsunade_momentum_and_shred_stacks() {
        let prep = setup(&[Character::Tsunade], &[Character::Soul]);
        let mut events = Vec::new();
        let mut b = Battle::new(&prep, 0, Some(&mut events));
        b.shred(0, 1, false);
        b.shred(0, 1, false);
        b.shred(0, 1, false);
        assert_eq!(b.shreds.len(), 2);
        assert_eq!(b.effective_defense(0, 1).physical_defense, 3);
        b.character_attack(
            0,
            Strike {
                damage: Damage::Physical,
                shape: Shape::Single,
                quarters: 3,
            },
            Some(1),
            3,
            0,
            true,
        );
        drop(b);
        assert!(
            events
                .iter()
                .filter(|e| matches!(e, Event::ProgressAdjusted { .. }))
                .count()
                >= 2
        );
    }

    #[test]
    fn tidal_wave_hits_each_enemy_for_full_single_target_damage() {
        let mut prep = setup(&[Character::Angel], &[Character::Soul, Character::Aurora]);
        prep.units[0].crit_quarters = 0;
        let mut b = Battle::new(&prep, 0, None);
        b.character_ultimate(0);
        let Ability::Strike(basic) = prep.units[0].basic else { panic!("missing basic") };
        let hits = b.character_attack(0, basic, None, u32::from(basic.quarters), 0, true);
        assert_eq!(hits.len, 2);
        assert!(hits.lost[0] > 0);
        assert_eq!(hits.lost[0], hits.lost[1]);
    }

    #[test]
    fn angel_hydrates_while_stunned_and_cycles_pressure_jet() {
        let prep = setup(&[Character::Angel, Character::Soul], &[Character::Logan]);
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].hp = 80;
        b.units[0].stunned = 1;
        b.extended_start(0);
        assert_eq!(b.units[0].hp, 85);
        b.character_ultimate(0);
        assert_eq!(b.units[0].hp, 85);
        b.extended_start(0);
        assert_eq!(b.units[0].hp, 95);
        b.units[0].stunned = 0;
        for expected in [1, 0, 1] {
            b.sp[0] = 5;
            b.extended_turn(0, true);
            assert_eq!(b.character_state[0].extra.mode, expected);
        }
    }

    #[test]
    fn aurora_glow_transfers_and_field_amplifies_vulnerability() {
        let prep = setup(
            &[Character::Aurora, Character::Lily],
            &[Character::Soul, Character::Dylan],
        );
        let mut b = Battle::new(&prep, 0, None);
        b.extended_turn(0, true);
        b.extended_turn(0, true);
        assert_eq!(b.vulnerability_tenths(3), 0);
        b.character_ultimate(0);
        assert_eq!(b.character_state[0].extra.field, 2);
        assert_eq!(b.vulnerability_tenths(3), 60);
        b.units[2].hp = 0;
        b.extended_death(2);
        assert_eq!(b.character_state[3].extra.glow, 3);
        assert_eq!(b.vulnerability_tenths(3), 90);
        b.units[0].hp = 0;
        assert_eq!(b.vulnerability_tenths(3), 0);
    }

    #[test]
    fn shade_boosts_chance_and_grants_party_speed_and_energy() {
        let prep = setup(&[Character::Shade, Character::Dylan], &[Character::Logan]);
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.critical_chance(1), 90);
        assert_eq!(b.shade_bonus(1), 50);
        let before = b.units[1].energy;
        b.character_ultimate(0);
        assert_eq!(b.units[1].energy, (before + 20).min(100));
        assert_eq!(b.character_state[0].extra.field, 2);
        assert_eq!(b.current_speed(1), 54);
        assert_eq!(prep.units[0].ultimate_cost, 100);
        b.sp[0] = 2;
        b.units[1].hp -= 20;
        b.shade_eclipse(0);
        assert_eq!(b.sp[0], 1);
    }

    #[test]
    fn wide_timing_agrees_on_former_overflow_seed() {
        let prep = setup(
            &[
                Character::Logan,
                Character::Lily,
                Character::Tsunade,
                Character::Angel,
            ],
            &[
                Character::Aurora,
                Character::Shade,
                Character::Soul,
                Character::Luna,
            ],
        );
        let seed = 24786;
        let narrow = Battle::new(&prep, seed, None).run();
        assert_ne!(narrow.outcome, Outcome::TimingError);
        let wide = Battle::new_with_mode(&prep, seed, None, true).run();
        assert!(!matches!(
            wide.outcome,
            Outcome::TimingError | Outcome::Stalled
        ));
        assert_eq!(narrow, wide);
        assert_eq!(simulate(&prep, seed), wide);
        assert_eq!(trace_battle(&prep, seed).0, wide);
    }

    #[test]
    fn wide_and_narrow_schedulers_agree_on_ordinary_seeds() {
        let prep = setup(
            &[
                Character::Tsunade,
                Character::Angel,
                Character::Dylan,
                Character::Logan,
            ],
            &[
                Character::Aurora,
                Character::Luna,
                Character::Lily,
                Character::Shade,
            ],
        );
        for seed in 0..50 {
            let narrow = Battle::new(&prep, seed, None).run();
            let wide = Battle::new_with_mode(&prep, seed, None, true).run();
            assert_eq!(narrow, wide);
        }
    }

    #[test]
    fn all_kits_are_deterministic_across_workers_and_traces() {
        let rosters = [
            (
                [
                    Character::Logan,
                    Character::Lily,
                    Character::Tsunade,
                    Character::Angel,
                ],
                [
                    Character::Aurora,
                    Character::Shade,
                    Character::Soul,
                    Character::Luna,
                ],
            ),
            (
                [
                    Character::Dawn,
                    Character::Dylan,
                    Character::Aurora,
                    Character::Shade,
                ],
                [
                    Character::Angel,
                    Character::Tsunade,
                    Character::Lily,
                    Character::Logan,
                ],
            ),
        ];
        let seeds: Vec<_> = (0..200).collect();
        for (a, e) in rosters {
            let prep = setup(&a, &e);
            let serial = simulate_parallel(&prep, &seeds, 1);
            assert_eq!(serial, simulate_parallel(&prep, &seeds, 4));
            for (&seed, expected) in seeds.iter().zip(serial) {
                assert!(!matches!(
                    expected.outcome,
                    Outcome::TimingError | Outcome::Stalled
                ));
                assert_eq!(simulate(&prep, seed), expected);
                assert_eq!(trace_battle(&prep, seed).0, expected);
            }
        }
    }
}
