//! Source-configured damage storage for timed Kinetic effects.

/// A single Kinetic activation. The source determines its duration and release
/// percentage. Callers supply actual damage received and decide how to target
/// and resolve the released amount.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Kinetic {
    remaining_turns: u32,
    release_percent: u32,
    stored_damage: u64,
}

impl Kinetic {
    /// Returns None for a zero-duration effect.
    pub fn new(duration_turns: u32, release_percent: u32) -> Option<Self> {
        (duration_turns > 0).then_some(Self {
            remaining_turns: duration_turns,
            release_percent,
            stored_damage: 0,
        })
    }

    /// Record damage after mitigation. The caller determines whether shield
    /// absorption counts toward damage received for the originating mechanic.
    pub fn store(&mut self, damage: u64) {
        if self.remaining_turns > 0 {
            self.stored_damage = self.stored_damage.saturating_add(damage);
        }
    }

    /// Advance one duration tick. Returns the release amount exactly once,
    /// when the effect expires, rounded to the nearest whole damage point.
    pub fn tick(&mut self) -> Option<u64> {
        if self.remaining_turns == 0 {
            return None;
        }
        self.remaining_turns -= 1;
        if self.remaining_turns != 0 {
            return None;
        }
        let amount = (u128::from(self.stored_damage) * u128::from(self.release_percent) + 50) / 100;
        Some(amount.min(u128::from(u64::MAX)) as u64)
    }

    pub fn remaining_turns(&self) -> u32 {
        self.remaining_turns
    }
}

#[cfg(test)]
mod tests {
    use super::Kinetic;

    #[test]
    fn stores_and_releases_once_at_expiry() {
        let mut effect = Kinetic::new(2, 50).unwrap();
        effect.store(30);
        assert_eq!(effect.tick(), None);
        effect.store(21);
        assert_eq!(effect.tick(), Some(26));
        effect.store(100);
        assert_eq!(effect.tick(), None);
        assert_eq!(effect.remaining_turns(), 0);
    }

    #[test]
    fn source_controls_duration_and_percentage() {
        assert!(Kinetic::new(0, 50).is_none());
        let mut effect = Kinetic::new(1, 150).unwrap();
        effect.store(20);
        assert_eq!(effect.tick(), Some(30));
        let mut empty = Kinetic::new(1, 50).unwrap();
        assert_eq!(empty.tick(), Some(0));
    }
}

use super::{defended, rounded, Battle, Damage, DamageBasis, Shape, MAX_UNITS};

#[derive(Clone, Copy)]
pub(super) struct Active {
    remaining: u8,
    percent: u16,
    stored: i64,
    applied_turn: u32,
    damage: Damage,
    shape: Shape,
    full_per_target: bool,
}

impl Battle<'_, '_> {
    pub(super) fn kinetic_status(&self, actor: usize, out: &mut super::trace::Statuses) {
        if let Some(effect) = self.kinetic.as_ref().and_then(|state| state[actor]) {
            out.insert((actor, "status.kinetic"), (i64::from(effect.remaining), u32::from(effect.remaining)));
        }
    }

    pub(super) fn kinetic_start(&mut self, actor: usize, turns: u8, percent: u16, damage: Damage, shape: Shape) {
        if turns == 0 { return; }
        if self.kinetic.is_none() { self.kinetic = Some(Box::new([None; MAX_UNITS])); }
        self.status_grant(actor, actor, "status.kinetic", |b| {
            b.kinetic.as_mut().unwrap()[actor] = Some(Active {
                remaining: turns, percent, stored: 0, applied_turn: b.units[actor].turns,
                damage, shape, full_per_target: false,
            });
        });
    }

    /// Sources such as Battle Cry can release the entire pool to each enemy.
    pub(super) fn kinetic_full_aoe(&mut self, actor: usize, turns: u8, percent: u16, damage: Damage) {
        self.kinetic_start(actor, turns, percent, damage, Shape::Aoe);
        if let Some(effect) = self.kinetic.as_mut().and_then(|state| state[actor].as_mut()) {
            effect.full_per_target = true;
        }
    }

    /// Store actual HP lost after mitigation and shields, excluding overkill.
    pub(super) fn kinetic_store(&mut self, actor: usize, lost: i64) {
        if lost <= 0 { return; }
        if let Some(effect) = self.kinetic.as_mut().and_then(|state| state[actor].as_mut()) {
            effect.stored = effect.stored.saturating_add(lost);
        }
    }

    pub(super) fn kinetic_finish(&mut self, actor: usize) {
        let Some(mut effect) = self.kinetic.as_ref().and_then(|state| state[actor]) else { return };
        if self.units[actor].hp <= 0 {
            self.kinetic.as_mut().unwrap()[actor] = None;
            return;
        }
        if effect.applied_turn >= self.units[actor].turns { return; }
        effect.remaining -= 1;
        self.status_edit(actor, actor, "status.ticked", None, |b| {
            b.kinetic.as_mut().unwrap()[actor] = (effect.remaining > 0).then_some(effect);
        });
        if effect.remaining > 0 || effect.stored == 0 { return; }
        let pool = rounded(effect.stored.saturating_mul(i64::from(effect.percent)), 100);
        let side = 1 - self.prep.side(actor);
        let mut targets = [0usize; super::MAX_TEAM];
        let mut count = 0;
        let primary = if effect.shape == Shape::Aoe { None } else { self.random_living(side, None) };
        for i in self.prep.range(side) {
            if self.units[i].hp <= 0 { continue; }
            if effect.shape == Shape::Aoe || primary.is_some_and(|p| {
                if effect.shape == Shape::Single { p == i } else { p.abs_diff(i) <= 1 }
            }) {
                targets[count] = i;
                count += 1;
            }
        }
        let attack = self.effective_attack(actor).max(1);
        for (position, &target) in targets[..count].iter().enumerate() {
            let raw = if effect.full_per_target { pool } else { super::damage_share(pool, position, count) };
            let amount = defended(raw, attack, self.effective_defense(actor, target), effect.damage);
            self.derived_damage(actor, target, amount, "kinetic.release", DamageBasis {
                source_amount: effect.stored, percent_quarters: u32::from(effect.percent) * 4, pool,
            });
        }
    }
}

#[cfg(test)]
mod combat_tests {
    use super::*;
    use crate::{reference_unit, Ability, Prepared, Strike};

    #[test]
    fn stores_real_hp_loss_and_releases_after_owner_turns() {
        let unit = crate::UnitSpec { hp: 1000, attack: 100, crit_quarters: 0, ..reference_unit() };
        let prep = Prepared::new(&[unit], &[unit], 100).unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        battle.units[0].turns = 1;
        battle.ability(0, Ability::Kinetic {
            turns: 2, release_percent: 50, damage: Damage::True, shape: Shape::Single,
        }, false);
        battle.units[0].shield = 10;
        battle.resolve_targets(1, Strike { damage: Damage::True, shape: Shape::Single, quarters: 4 }, &[0], 4, 0);
        assert_eq!(battle.units[0].hp, 910);
        battle.finish_turn(0).unwrap();
        assert_eq!(battle.units[1].hp, 1000);
        battle.units[0].turns = 2;
        battle.finish_turn(0).unwrap();
        assert_eq!(battle.units[1].hp, 1000);
        battle.units[0].turns = 3;
        battle.finish_turn(0).unwrap();
        assert_eq!(battle.units[1].hp, 955);
        battle.finish_turn(0).unwrap();
        assert_eq!(battle.units[1].hp, 955);
    }

    #[test]
    fn derived_damage_is_stored_and_reapplication_resets() {
        let unit = crate::UnitSpec { hp: 1000, ..reference_unit() };
        let prep = Prepared::new(&[unit], &[unit], 100).unwrap();
        let mut battle = Battle::new(&prep, 0, None);
        battle.kinetic_start(0, 2, 100, Damage::True, Shape::Aoe);
        battle.derived_damage(1, 0, 20, "status.corrosion.tick", DamageBasis {
            source_amount: 20, percent_quarters: 400, pool: 20,
        });
        battle.kinetic_start(0, 1, 100, Damage::True, Shape::Aoe);
        battle.units[0].turns = 1;
        battle.kinetic_finish(0);
        assert_eq!(battle.units[1].hp, 1000);
    }
}
