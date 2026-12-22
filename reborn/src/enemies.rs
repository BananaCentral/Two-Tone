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
        let (hp, attack, pd, md, speed, damage, shape, quarters) = match self {
            Self::Monkey => (100, 20, 4, 4, 20, Damage::Mixed, Shape::Single, 4),
            Self::Goblin => (100, 30, 4, 2, 20, Damage::Physical, Shape::Single, 4),
            Self::Slime => (100, 20, 2, 8, 10, Damage::Magical, Shape::Single, 4),
            Self::Tiger => (200, 60, 6, 6, 60, Damage::Physical, Shape::Blast, 3),
            Self::Unicorn => (150, 30, 6, 10, 60, Damage::Magical, Shape::Blast, 3),
            Self::Bear => (450, 75, 9, 9, 45, Damage::Physical, Shape::Single, 4),
        };
        let basic = Ability::Strike(Strike {
            damage,
            shape,
            quarters,
            distributed: false,
        });
        let special = Ability::Strike(Strike {
            damage,
            shape: Shape::Blast,
            quarters: 4,
            distributed: false,
        });
        UnitSpec {
            hp,
            attack,
            physical_defense: pd,
            magical_defense: md,
            speed,
            crit_quarters: 40,
            basic,
            skill: special,
            ultimate: Ability::Strike(Strike {
                damage,
                shape: Shape::Aoe,
                quarters: 7,
                distributed: false,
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
    remaining: u8,
    applied_on_turn: u32,
}

#[derive(Default)]
pub(super) struct EnemyState {
    tiger_stacks: [u8; super::MAX_UNITS],
    bleed: [u8; super::MAX_UNITS],
    bleed_source: [Option<usize>; super::MAX_UNITS],
    vulnerability: Vec<Vulnerability>,
}

impl Battle<'_, '_> {
    pub(super) fn enemy_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        if let Some(state) = &self.enemy_state {
            if state.tiger_stacks[i] > 0 {
                out.insert(
                    (i, "tiger.attack_boost"),
                    (i64::from(state.tiger_stacks[i]) * 10, 0),
                );
            }
            if state.bleed[i] > 0 {
                out.insert((i, "status.bleed"), (i64::from(state.bleed[i]), 0));
            }
            for v in state.vulnerability.iter().filter(|v| v.target == i) {
                let entry = out.entry((i, "status.vulnerability")).or_insert((0, 0));
                entry.0 += 20;
                entry.1 = entry.1.max(u32::from(v.remaining));
            }
        }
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
        self.enemy_state.as_ref().map_or(0, |s| {
            s.vulnerability
                .iter()
                .filter(|v| v.target == target)
                .count() as i64
                * 20
        })
    }

    pub(super) fn enemy_start(&mut self, actor: usize) {
        let Some(state) = self.enemy_state.as_mut() else {
            return;
        };
        if state.bleed[actor] == 0 || self.units[actor].hp <= 0 {
            return;
        }
        state.bleed[actor] -= 1;
        let source = state.bleed_source[actor].unwrap_or(actor);
        let amount = rounded(i64::from(self.prep.units[actor].hp) * 2, 100);
        let damage = rounded(amount * (100 + self.vulnerability(actor)), 100);
        let damage = rounded(damage * (100 - self.enemy_fortified(actor)), 100);
        let crit = self.critical_chance(source);
        let damage = if damage > 0 && crit > 0 && self.rng.below(400) < u64::from(crit) {
            self.rune_critical_damage(source, damage)
        } else {
            damage
        };
        let absorbed = self.units[actor].shield.min(damage);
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
            },
        );
        if self.units[actor].hp == 0 {
            self.extended_death(actor);
        }
    }

    pub(super) fn enemy_finish(&mut self, actor: usize) {
        let Some(state) = self.enemy_state.as_mut() else {
            return;
        };
        let turn = self.units[actor].turns;
        for v in &mut state.vulnerability {
            if v.target == actor && v.applied_on_turn < turn {
                v.remaining = v.remaining.saturating_sub(1);
            }
        }
        state.vulnerability.retain(|v| v.remaining > 0);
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
                    if self.units[target].hp > 0 && self.units[target].stunned == 0 {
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
                if self.rng.below(100) < 25
                    && self.units[actor].hp > 0
                    && self.adjust_progress(actor, 200).is_none()
                {
                    self.timing_error = true;
                }
            }
            Enemy::Slime => {
                if self.units[primary].hp > 0 {
                    let turn = self.units[primary].turns;
                    self.enemy_state
                        .as_mut()
                        .unwrap()
                        .vulnerability
                        .push(Vulnerability {
                            target: primary,
                            remaining: 2,
                            applied_on_turn: turn,
                        });
                    self.effect(actor, primary, "slime.residue", 20);
                }
            }
            Enemy::Tiger if roll >= 60 && self.units[actor].hp > 0 => {
                let stacks = &mut self.enemy_state.as_mut().unwrap().tiger_stacks[actor];
                *stacks = (*stacks + 1).min(5);
            }
            Enemy::Unicorn if roll >= 60 => {
                let lost: i64 = hits.lost[..hits.len].iter().sum();
                self.heal(actor, rounded(lost * 20, 100));
            }
            Enemy::Bear if roll >= 90 => {
                let recoil = rounded(i64::from(spec.hp) * 10, 100);
                self.derived_damage(actor, actor, recoil, "bear.recoil");
            }
            Enemy::Bear if roll >= 60 => {
                for &target in &hits.targets[..hits.len] {
                    if self.units[target].hp > 0 {
                        let state = self.enemy_state.as_mut().unwrap();
                        let bleed = &mut state.bleed[target];
                        *bleed = (*bleed + 1).min(2);
                        state.bleed_source[target] = Some(actor);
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
    fn enemy_actions_match_python_reference() {
        for line in include_str!("../parity/enemies.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<_> = line.split_whitespace().collect();
            let enemy = match fields[0] {
                "monkey" => Enemy::Monkey,
                "goblin" => Enemy::Goblin,
                "slime" => Enemy::Slime,
                "tiger" => Enemy::Tiger,
                "unicorn" => Enemy::Unicorn,
                "bear" => Enemy::Bear,
                _ => panic!("unknown enemy"),
            };
            let roll = match fields[1] {
                "basic" => 0,
                "special" => 60,
                "ultimate" => 90,
                _ => panic!("unknown action"),
            };
            let ally = super::super::UnitSpec {
                hp: 1000,
                attack: 20,
                physical_defense: 4,
                magical_defense: 6,
                speed: 20,
                crit_quarters: 0,
                ..Character::Soul.spec().unwrap()
            };
            let mut prep = Prepared::against_enemies(&[ally], &[enemy], 500).unwrap();
            prep.units[1].crit_quarters = 0;
            let mut battle = Battle::new(&prep, 2, None);
            battle.units[1].hp /= 2;
            battle.enemy_action(1, enemy, roll);
            let actual = [
                battle.units[1].hp,
                battle.units[0].hp,
                battle.enemy_vulnerability(0),
                i64::from(battle.units[0].stunned),
                i64::from(battle.enemy_state.as_ref().unwrap().bleed[0]),
                battle.enemy_attack_bonus(1),
            ];
            let expected: Vec<i64> = fields[2..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }
    #[test]
    fn enemy_stats_and_battle_replay() {
        assert_eq!(Enemy::Tiger.spec().speed, 60);
        assert_eq!(Enemy::Bear.spec().hp, 450);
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
            remaining: 2,
            applied_on_turn: 0,
        });
        state.bleed[0] = 2;
        state.bleed_source[0] = Some(1);
        assert_eq!(b.vulnerability(0), 20);
        let hp = b.units[0].hp;
        b.enemy_start(0);
        assert!(b.units[0].hp < hp);
        b.units[0].turns = 1;
        b.enemy_finish(0);
        assert_eq!(b.vulnerability(0), 20);
        b.units[0].turns = 2;
        b.enemy_finish(0);
        assert_eq!(b.vulnerability(0), 0);
        assert_eq!(b.enemy_state.as_ref().unwrap().bleed[0], 1);
    }
}
