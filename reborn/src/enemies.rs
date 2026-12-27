//! Phase 1 enemy kits. Enemy actions do not consume party resources.
use super::{emit, rounded, Ability, Battle, Damage, Event, HitSet, Shape, Strike, UnitSpec};

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum Enemy {
    Monkey,
    Goblin,
    Slime,
    Tiger,
    Unicorn,
    Bear,
}

impl Enemy {
    /// Combat stats, including Tiger's permanent Swift speed boost.
    pub fn spec(self) -> UnitSpec {
        let (hp, attack, crit, pd, md, speed, damage, shape, quarters) = match self {
            Self::Monkey => (64, 16, 16, 3, 3, 32, Damage::Mixed, Shape::Single, 4),
            Self::Goblin => (80, 28, 10, 5, 3, 20, Damage::Physical, Shape::Single, 4),
            Self::Slime => (144, 16, 0, 4, 11, 8, Damage::Magical, Shape::Single, 4),
            Self::Tiger => (128, 48, 36, 4, 4, 72, Damage::Physical, Shape::Blast, 3),
            Self::Unicorn => (192, 32, 0, 10, 14, 64, Damage::Magical, Shape::Blast, 3),
            Self::Bear => (384, 60, 48, 6, 6, 60, Damage::Physical, Shape::Single, 4),
        };
        let basic = Ability::Strike(Strike {
            damage,
            shape,
            quarters,
        });
        let special = Ability::Strike(Strike {
            damage,
            shape: Shape::Blast,
            quarters: 4,
        });
        UnitSpec {
            hp,
            attack,
            physical_defense: pd,
            magical_defense: md,
            speed,
            crit_quarters: crit * 4,
            basic,
            skill: special,
            ultimate: Ability::Strike(Strike {
                damage,
                shape: Shape::Aoe,
                quarters: 7,
            }),
            ultimate_cost: 100,
            follow_up: None,
            follow_up_charges: 0,
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Vulnerability {
    target: usize,
    source: usize,
    remaining: u8,
    applied_on_turn: u32,
    trace_token: u64,
}

#[derive(Default)]
pub(super) struct EnemyState {
    tiger_stacks: [u8; super::MAX_UNITS],
    bleed: [u8; super::MAX_UNITS],
    bleed_turns: [[u8; 3]; super::MAX_UNITS],
    bleed_source: [Option<usize>; super::MAX_UNITS],
    vulnerability: Vec<Vulnerability>,
}

impl EnemyState {
    fn add_bleed(&mut self, target: usize, count: u8, cap: u8) {
        let turns = &mut self.bleed_turns[target][..usize::from(cap.min(3))];
        for _ in 0..count {
            let slot = turns.iter().enumerate().min_by_key(|(_, t)| **t).unwrap().0;
            turns[slot] = 2;
        }
        self.bleed[target] = turns.iter().filter(|&&turns| turns > 0).count() as u8;
    }
}

impl Battle<'_, '_> {
    pub(super) fn has_enemy_debuffs(&self, target: usize) -> bool {
        self.enemy_state.as_ref().is_some_and(|s| s.bleed[target] > 0 || s.vulnerability.iter().any(|v| v.target == target))
    }

    pub(super) fn transfer_bleed(&mut self, target: usize, next: usize) {
        if self.is_immune(next) { return; }
        let Some(state) = self.enemy_state.as_ref() else { return; };
        let count = state.bleed[target];
        let Some(source) = state.bleed_source[target] else { return; };
        if count == 0 { return; }
        let turns = state.bleed_turns[target];
        let cap = self.dot_cap(source, 2).min(3) as usize;
        self.trace_bleed(target, count, 0, "status.removed");
        let state = self.enemy_state.as_mut().unwrap();
        state.bleed[target] = 0;
        state.bleed_turns[target] = [0; 3];
        state.bleed_source[target] = None;
        let before = state.bleed[next];
        let old_source = state.bleed_source[next];
        let mut durations = turns;
        durations.sort_unstable_by(|a, b| b.cmp(a));
        let mut needed = count.div_ceil(2);
        let mut updated = state.bleed_turns[next];
        for duration in durations {
            if needed == 0 || duration == 0 { break; }
            if let Some(slot) = updated[..cap].iter_mut().find(|t| **t == 0) {
                *slot = duration;
                needed -= 1;
            }
        }
        let after = updated.iter().filter(|&&t| t > 0).count() as u8;
        if after == before { return; }
        if before > 0 && old_source != Some(source) {
            self.trace_bleed(next, before, 0, "status.removed");
        }
        let token = if before == 0 || old_source != Some(source) {
            self.next_trace_status_token()
        } else {
            self.trace_tokens.as_ref().map_or(0, |t| t.bleed[next])
        };
        let state = self.enemy_state.as_mut().unwrap();
        state.bleed_turns[next] = updated;
        state.bleed[next] = after;
        state.bleed_source[next] = Some(source);
        if let Some(tokens) = self.trace_tokens.as_mut() { tokens.bleed[next] = token; }
        self.trace_bleed(next, if old_source == Some(source) { before } else { 0 }, after,
            if before > 0 && old_source == Some(source) { "status.refreshed" } else { "status.applied" });
    }

    pub(super) fn clear_enemy_debuffs(&mut self, target: usize) {
        let Some(state) = self.enemy_state.as_ref() else { return; };
        let bleed = state.bleed[target];
        if bleed > 0 {
            self.trace_bleed(target, bleed, 0, "status.removed");
            let state = self.enemy_state.as_mut().unwrap();
            state.bleed[target] = 0;
            state.bleed_turns[target] = [0; 3];
            state.bleed_source[target] = None;
        }
        let state = self.enemy_state.as_mut().unwrap();
        let mut removed = Vec::new();
        state.vulnerability.retain(|v| {
            if v.target == target { removed.push(*v); false } else { true }
        });
        for v in removed { self.trace_vulnerability(v, "status.removed"); }
    }

    pub(super) fn enemy_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        if let Some(state) = &self.enemy_state {
            if state.tiger_stacks[i] > 0 {
                out.insert(
                    (i, "tiger.attack_boost"),
                    (i64::from(state.tiger_stacks[i]) * 10, 0),
                );
            }
        }
    }

    #[inline]
    fn trace_bleed(&mut self, target: usize, before: u8, after: u8, transition: &'static str) {
        let Some(tokens) = self.trace_tokens.as_ref() else {
            return;
        };
        let state = self.enemy_state.as_ref().unwrap();
        let token = tokens.bleed[target];
        if token == 0 {
            return;
        }
        let source = state.bleed_source[target].unwrap_or(target);
        emit(
            &mut self.trace,
            Event::StackStatus {
                token,
                actor: if transition == "status.applied" || transition == "status.refreshed" {
                    source
                } else {
                    target
                },
                source,
                target,
                mechanic: "status.bleed",
                tag: "effect.dot",
                transition,
                before: i64::from(before),
                after: i64::from(after),
                remaining: if transition == "status.removed" { 0 } else { u32::from(*state.bleed_turns[target].iter().max().unwrap()) },
                value: 2,
                tick_at: "turn_start",
            },
        );
    }

    fn trace_vulnerability(&mut self, v: Vulnerability, transition: &'static str) {
        if v.trace_token == 0 {
            return;
        }
        emit(
            &mut self.trace,
            Event::StackStatus {
                token: v.trace_token,
                actor: if transition == "status.applied" {
                    v.source
                } else {
                    v.target
                },
                source: v.source,
                target: v.target,
                mechanic: "status.vulnerability",
                tag: "effect.debuff",
                transition,
                before: if transition == "status.applied" {
                    0
                } else {
                    25
                },
                after: if matches!(transition, "status.expired" | "status.removed") {
                    0
                } else {
                    25
                },
                remaining: if transition == "status.removed" { 0 } else { u32::from(v.remaining) },
                value: 2,
                tick_at: "turn_end",
            },
        );
    }

    pub(super) fn enemy_attack_bonus(&self, actor: usize) -> i64 {
        self.enemy_state
            .as_ref()
            .map_or(0, |s| i64::from(s.tiger_stacks[actor]) * 10)
    }

    pub(super) fn enemy_fortified(&self, target: usize) -> i64 {
        if self.prep.enemies[target] == Some(Enemy::Unicorn) {
            25
        } else {
            0
        }
    }

    pub(super) fn enemy_vulnerability(&self, target: usize) -> i64 {
        let value = 25;
        self.enemy_state.as_ref().map_or(0, |s| {
            s.vulnerability
                .iter()
                .filter(|v| v.target == target)
                .count() as i64
                * value
        })
    }

    pub(super) fn enemy_start(&mut self, actor: usize) {
        let Some(state) = self.enemy_state.as_mut() else {
            return;
        };
        if state.bleed[actor] == 0 || self.units[actor].hp <= 0 {
            return;
        }
        let before = state.bleed[actor];
        let remaining = {
            let turns = &mut state.bleed_turns[actor];
            for remaining in turns.iter_mut() {
                *remaining = remaining.saturating_sub(1);
            }
            let remaining = turns.iter().filter(|&&turns| turns > 0).count() as u8;
            state.bleed[actor] = remaining;
            remaining
        };
        let source = state.bleed_source[actor].unwrap_or(actor);
        self.trace_bleed(actor, before, remaining, "status.ticked");
        let stacks = before;
        let amount = rounded(i64::from(self.prep.units[actor].hp) * 2, 100) * i64::from(stacks);
        let damage = rounded(amount * (1000 + self.vulnerability_tenths(actor)), 1000);
        let damage = rounded(damage * (100 - self.enemy_fortified(actor)), 100);
        let crit = self.critical_chance(source);
        let damage = if damage > 0 && crit > 0 && self.rng.below(400) < u64::from(crit) {
            self.rune_critical_damage(source, damage)
        } else {
            damage
        };
        let absorbed = self.units[actor].shield.min(damage);
        let shield_before = self.units[actor].shield;
        let hp_before = self.units[actor].hp;
        self.units[actor].shield -= absorbed;
        let lost = self.units[actor].hp.min(damage - absorbed);
        self.units[actor].hp -= lost;
        emit(
            &mut self.trace,
            Event::DerivedDamage {
                source,
                target: actor,
                effect: "bleed",
                hp_lost: lost,
                hp_before,
                final_damage: damage,
                absorbed,
                basis: Some(super::DamageBasis {
                    source_amount: i64::from(self.prep.units[actor].hp),
                    percent_quarters: 8 * u32::from(stacks),
                    pool: amount,
                }),
                critical: false,
            },
        );
        self.trace_shield_change(source, actor, shield_before, self.units[actor].shield);
        if hp_before > 0 && self.units[actor].hp == 0 {
            emit(
                &mut self.trace,
                Event::Knockout {
                    source,
                    target: actor,
                    execute: false,
                    hp_before,
                },
            );
        }
        if remaining == 0 {
            self.trace_bleed(actor, 0, 0, "status.expired");
        }
        if self.units[actor].hp == 0 {
            self.extended_death(actor);
        }
    }

    pub(super) fn enemy_finish(&mut self, actor: usize) {
        if self.trace.is_none() {
            if let Some(state) = self.enemy_state.as_mut() {
                let turn = self.units[actor].turns;
                for v in &mut state.vulnerability {
                    if v.target == actor && v.applied_on_turn < turn {
                        v.remaining = v.remaining.saturating_sub(1);
                    }
                }
                state.vulnerability.retain(|v| v.remaining > 0);
            }
            return;
        }
        let Some(state) = self.enemy_state.as_ref() else {
            return;
        };
        let turn = self.units[actor].turns;
        let count = state.vulnerability.len();
        for i in 0..count {
            let v = &mut self.enemy_state.as_mut().unwrap().vulnerability[i];
            if v.target == actor && v.applied_on_turn < turn {
                v.remaining = v.remaining.saturating_sub(1);
                let copy = *v;
                self.trace_vulnerability(
                    copy,
                    if copy.remaining == 0 {
                        "status.expired"
                    } else {
                        "status.ticked"
                    },
                );
            }
        }
        self.enemy_state
            .as_mut()
            .unwrap()
            .vulnerability
            .retain(|v| v.remaining > 0);
    }

    fn enemy_primary(&mut self, actor: usize, shape: Shape) -> Option<usize> {
        if shape != Shape::Aoe {
            if let Some(target) = self.taunt_target(actor) {
                return Some(target);
            }
        }
        let side = 1 - self.prep.side(actor);
        if shape == Shape::Aoe {
            return self.prep.range(side).find(|&i| self.units[i].hp > 0);
        }
        if shape != Shape::Blast {
            return self.random_living(side, None);
        }
        let range = self.prep.range(side);
        let mut choices = [0; super::MAX_TEAM];
        let (mut best, mut count) = (0, 0);
        for i in range.clone() {
            if self.units[i].hp <= 0 {
                continue;
            }
            let hits = range
                .clone()
                .filter(|&j| i.abs_diff(j) <= 1 && self.units[j].hp > 0)
                .count();
            if hits > best {
                best = hits;
                count = 0;
            }
            if hits == best {
                choices[count] = i;
                count += 1;
            }
        }
        if count == 0 {
            None
        } else {
            Some(choices[self.rng.below(count as u64) as usize])
        }
    }

    pub(super) fn enemy_turn(&mut self, actor: usize, enemy: Enemy) {
        let roll = match enemy {
            Enemy::Monkey | Enemy::Goblin | Enemy::Slime => 0,
            Enemy::Tiger | Enemy::Unicorn => self.rng.below(90),
            Enemy::Bear => self.rng.below(100),
        };
        self.enemy_action(actor, enemy, roll);
    }

    fn enemy_action(&mut self, actor: usize, enemy: Enemy, roll: u64) {
        let spec = self.prep.units[actor];
        let action = if roll < 60 {
            spec.basic
        } else if roll < 90 {
            spec.skill
        } else {
            spec.ultimate
        };
        let Ability::Strike(strike) = action else {
            return;
        };
        let Some(primary) = self.enemy_primary(actor, strike.shape) else {
            return;
        };
        let hits: HitSet = self.character_attack(
            actor,
            strike,
            Some(primary),
            u32::from(strike.quarters),
            0,
            true,
        );
        match enemy {
            Enemy::Monkey => {
                if self.rng.below(100) < 15 {
                    let target = primary;
                    if self.units[target].hp > 0 && self.units[target].stunned == 0 && !self.is_immune(target) {
                        self.units[target].stunned = 1;
                        self.units[target].stun_source = Some(actor);
                        emit(
                            &mut self.trace,
                            Event::StunApplied {
                                source: actor,
                                target,
                                turns: 1,
                            },
                        );
                    }
                }
            }
            Enemy::Goblin => {
                if self.rng.below(100)
                    < 20
                    && self.units[actor].hp > 0
                    && self
                        .adjust_progress(actor, 100)
                        .is_none()
                {
                    self.timing_error = true;
                }
            }
            Enemy::Slime => {
                if self.units[primary].hp > 0 && !self.is_immune(primary) {
                    let turn = self.units[primary].turns;
                    let vulnerability = Vulnerability {
                        target: primary,
                        source: actor,
                        remaining: 2,
                        applied_on_turn: turn,
                        trace_token: self.next_trace_status_token(),
                    };
                    self.enemy_state
                        .as_mut()
                        .unwrap()
                        .vulnerability
                        .push(vulnerability);
                    self.trace_vulnerability(vulnerability, "status.applied");
                    self.effect(
                        actor,
                        primary,
                        "slime.residue",
                        25,
                    );
                }
            }
            Enemy::Tiger if roll >= 60 && self.units[actor].hp > 0 => {
                self.status_grant(actor, actor, "tiger.attack_boost", |b| {
                    let stacks = &mut b.enemy_state.as_mut().unwrap().tiger_stacks[actor];
                    *stacks = (*stacks + 1).min(5);
                });
            }
            Enemy::Unicorn if roll >= 60 => {
                let lost: i64 = hits.lost[..hits.len].iter().sum();
                self.heal(actor, actor, rounded(lost * 20, 100));
            }
            Enemy::Bear if roll >= 90 => {
                let recoil = rounded(i64::from(spec.hp) * 10, 100);
                self.derived_damage(
                    actor,
                    actor,
                    recoil,
                    "bear.recoil",
                    super::DamageBasis {
                        source_amount: i64::from(spec.hp),
                        percent_quarters: 40,
                        pool: recoil,
                    },
                );
            }
            Enemy::Bear if roll >= 60 => {
                for &target in &hits.targets[..hits.len] {
                    if self.units[target].hp > 0 && !self.is_immune(target) {
                        let count = self.dot_stacks(target, 1);
                        let cap = self.dot_cap(actor, 2);
                        if self.trace.is_none() {
                            let state = self.enemy_state.as_mut().unwrap();
                            state.add_bleed(target, count, cap);
                            state.bleed_source[target] = Some(actor);
                            continue;
                        }
                        let old = self.enemy_state.as_ref().unwrap().bleed[target];
                        let old_source = self.enemy_state.as_ref().unwrap().bleed_source[target];
                        let same = old > 0 && old_source == Some(actor);
                        if old > 0 && !same {
                            self.trace_bleed(target, old, 0, "status.removed");
                        }
                        let token = if same {
                            self.trace_tokens.as_ref().unwrap().bleed[target]
                        } else {
                            self.next_trace_status_token()
                        };
                        let state = self.enemy_state.as_mut().unwrap();
                        state.add_bleed(target, count, cap);
                        state.bleed_source[target] = Some(actor);
                        self.trace_tokens.as_mut().unwrap().bleed[target] = token;
                        let after = state.bleed[target];
                        self.trace_bleed(
                            target,
                            if same { old } else { 0 },
                            after,
                            if same {
                                "status.refreshed"
                            } else {
                                "status.applied"
                            },
                        );
                    }
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{simulate, simulate_parallel, trace_battle, Character, Prepared};
    #[test]
    fn cosmic_veil_transfers_bleed_to_next_living_target() {
        let prep = Prepared::against_enemies(&[Character::Aurora.spec().unwrap()],
            &[Enemy::Bear, Enemy::Slime], 100).unwrap()
            .with_characters(&[Character::Aurora, Character::Generic, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        let state = b.enemy_state.as_mut().unwrap();
        state.add_bleed(1, 3, 3);
        state.bleed_source[1] = Some(0);
        b.units[1].hp = 0;
        b.extended_death(1);
        let state = b.enemy_state.as_ref().unwrap();
        assert_eq!(state.bleed[1], 0);
        assert_eq!(state.bleed[2], 2);
    }

    #[test]
    fn cleanse_removes_bleed_and_vulnerability() {
        let units = [crate::reference_unit()];
        let prep = crate::Prepared::against_enemies(&units, &[Enemy::Bear], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        let state = b.enemy_state.as_mut().unwrap();
        state.add_bleed(0, 2, 2);
        state.bleed_source[0] = Some(1);
        state.vulnerability.push(Vulnerability {
            target: 0, source: 1, remaining: 2, applied_on_turn: 0, trace_token: 0,
        });
        assert!(b.has_enemy_debuffs(0));
        b.cleanse(0, 0);
        assert!(!b.has_enemy_debuffs(0));
    }

    #[test]
    fn phase_one_enemy_stats_and_actions() {
        let expected = [
            (
                Enemy::Monkey,
                64,
                16,
                16,
                3,
                3,
                32,
                Damage::Mixed,
                Shape::Single,
                4,
            ),
            (
                Enemy::Goblin,
                80,
                28,
                10,
                5,
                3,
                20,
                Damage::Physical,
                Shape::Single,
                4,
            ),
            (
                Enemy::Slime,
                144,
                16,
                0,
                4,
                11,
                8,
                Damage::Magical,
                Shape::Single,
                4,
            ),
            (
                Enemy::Tiger,
                128,
                48,
                36,
                4,
                4,
                72,
                Damage::Physical,
                Shape::Blast,
                3,
            ),
            (
                Enemy::Unicorn,
                192,
                32,
                0,
                10,
                14,
                64,
                Damage::Magical,
                Shape::Blast,
                3,
            ),
            (
                Enemy::Bear,
                384,
                60,
                48,
                6,
                6,
                60,
                Damage::Physical,
                Shape::Single,
                4,
            ),
        ];
        for (enemy, hp, attack, crit, pd, md, speed, damage, shape, quarters) in expected {
            let spec = enemy.spec();
            assert_eq!(
                (
                    spec.hp,
                    spec.attack,
                    spec.crit_quarters,
                    spec.physical_defense,
                    spec.magical_defense,
                    spec.speed
                ),
                (hp, attack, crit * 4, pd, md, speed)
            );
            assert!(
                matches!(spec.basic, Ability::Strike(s) if s.damage == damage && s.shape == shape && s.quarters == quarters)
            );
        }
    }
    #[test]
    fn grunt_passive_proc_boundaries() {
        let ally = super::super::UnitSpec {
            hp: 1000,
            crit_quarters: 0,
            ..Character::Soul.spec().unwrap()
        };
        for (enemy, roll, triggers) in [
            (Enemy::Monkey, 14, true),
            (Enemy::Monkey, 15, false),
            (Enemy::Goblin, 19, true),
            (Enemy::Goblin, 20, false),
        ] {
            let prep = Prepared::against_enemies(&[ally], &[enemy], 500).unwrap();
            let mut events = Vec::new();
            let mut battle = Battle::new(&prep, 0, Some(&mut events));
            let _roll = crate::tests::FixedRollGuard::new(roll);
            battle.enemy_action(1, enemy, 0);
            let triggered =
                match enemy {
                    Enemy::Monkey => battle.units[0].stunned > 0,
                    Enemy::Goblin => battle.trace.as_ref().unwrap().iter().any(|event| {
                        matches!(event, Event::ProgressAdjusted { quarters: 100, .. })
                    }),
                    _ => unreachable!(),
                };
            assert_eq!(triggered, triggers, "{enemy:?} roll {roll}");
        }
    }

    #[test]
    fn elite_boss_effects_use_updated_stats() {
        let ally = super::super::UnitSpec {
            hp: 1000,
            crit_quarters: 0,
            ..Character::Soul.spec().unwrap()
        };
        let prep =
            Prepared::against_enemies(&[ally], &[Enemy::Tiger, Enemy::Unicorn, Enemy::Bear], 500)
                .unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        assert_eq!(battle.current_speed(1), 72);
        assert_eq!(battle.enemy_fortified(2), 25);
        for _ in 0..6 {
            battle.enemy_action(1, Enemy::Tiger, 60);
        }
        assert_eq!(battle.enemy_attack_bonus(1), 50);
        battle.enemy_action(3, Enemy::Bear, 90);
        assert_eq!(battle.units[3].hp, 346);
    }

    #[test]
    fn enemy_stats_and_battle_replay() {
        assert_eq!(Enemy::Tiger.spec().speed, 72);
        assert_eq!(Enemy::Bear.spec().hp, 384);
        let allies = [
            Character::Soul.spec().unwrap(),
            Character::Dawn.spec().unwrap(),
            Character::Lily.spec().unwrap(),
            Character::Logan.spec().unwrap(),
        ];
        let p = Prepared::against_enemies(
            &allies,
            &[Enemy::Bear, Enemy::Tiger, Enemy::Goblin, Enemy::Slime],
            500,
        )
        .unwrap()
        .with_characters(&[
            Character::Soul,
            Character::Dawn,
            Character::Lily,
            Character::Logan,
            Character::Generic,
            Character::Generic,
            Character::Generic,
            Character::Generic,
        ])
        .unwrap();
        let seeds: Vec<_> = (0..500).collect();
        assert_eq!(
            simulate_parallel(&p, &seeds, 1),
            simulate_parallel(&p, &seeds, 4)
        );
        for seed in 0..50 {
            assert_eq!(simulate(&p, seed), trace_battle(&p, seed).0);
        }
    }
    #[test]
    fn residue_and_bleed_tick_and_expire() {
        let p = Prepared::against_enemies(&[Character::Soul.spec().unwrap()], &[Enemy::Slime], 500)
            .unwrap();
        let mut b = Battle::new(&p, 0, None);
        let state = b.enemy_state.as_mut().unwrap();
        state.vulnerability.push(Vulnerability {
            target: 0,
            source: 1,
            remaining: 2,
            applied_on_turn: 0,
            trace_token: 0,
        });
        state.add_bleed(0, 1, 2);
        state.add_bleed(0, 1, 2);
        state.bleed_source[0] = Some(1);
        assert_eq!(b.vulnerability_tenths(0), 250);
        let hp = b.units[0].hp;
        b.enemy_start(0);
        assert!(b.units[0].hp < hp);
        b.units[0].turns = 1;
        b.enemy_finish(0);
        assert_eq!(b.vulnerability_tenths(0), 250);
        b.units[0].turns = 2;
        b.enemy_finish(0);
        assert_eq!(b.vulnerability_tenths(0), 0);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[0], 2);
        b.enemy_start(0);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[0], 0);
    }
}
