//! Hunter's No Guard, Duality and Battle Cry.
use super::{rounded, Battle, Character, Damage, Shape, Strike};

impl Battle<'_, '_> {
    /// No Guard converts incoming shields into HP, up to twice maximum HP.
    pub(super) fn gain_shield(&mut self, source: usize, target: usize, amount: i64) {
        if self.units[target].hp <= 0 || amount <= 0 { return; }
        if self.prep.characters[target] == Character::Hunter {
            self.heal(source, target, amount);
            self.effect(source, target, "hunter.no_guard", amount);
            return;
        }
        let before = self.units[target].shield;
        self.units[target].shield = before.saturating_add(amount);
        self.trace_shield_change(source, target, before, self.units[target].shield);
        super::emit(&mut self.trace, super::Event::Shield { target, amount });
    }

    pub(super) fn hunter_fortified(&self, target: usize) -> i64 {
        if self.character_state[target].extra.hunter_fortified > 0 { 25 } else { 0 }
    }

    pub(super) fn hunter_duality(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        self.change_sp(side, -1, actor);
        if self.rune_state.is_some() { self.rune_skill_begin(actor); }
        self.status_grant(actor, actor, "status.fortified", |b| {
            let extra = &mut b.character_state[actor].extra;
            extra.hunter_fortified = 2;
            extra.hunter_fortified_turn = b.units[actor].turns;
        });
        let ally = self.rating_ally(actor);
        for target in [Some(actor), ally].into_iter().flatten() {
            self.status_grant(actor, target, "hunter.duality.damage", |b| {
                b.character_state[target].extra.hunter_duality = 2;
                b.character_state[target].extra.hunter_duality_turn = b.units[target].turns;
            });
            self.status_grant(actor, target, "hunter.critical", |b| {
                let extra = &mut b.character_state[target].extra;
                extra.hunter_crit = 2;
                extra.hunter_crit_turn = b.units[target].turns;
            });
        }
        self.status_grant(actor, actor, "hunter.empowered", |b| {
            b.character_state[actor].extra.hunter_empowered = true;
        });
        self.energy(actor, 20);
    }

    /// Duality amplifies physical damage throughout its duration.
    pub(super) fn hunter_duality_amp(&self, actor: usize, damage: Damage) -> u32 {
        if damage == Damage::Physical && self.character_state[actor].extra.hunter_duality > 0 {
            50
        } else {
            0
        }
    }

    pub(super) fn hunter_basic(&mut self, actor: usize) {
        let empowered = self.character_state[actor].extra.hunter_empowered;
        if empowered {
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.character_state[actor].extra.hunter_empowered = false;
            });
        }
        let shape = if empowered { Shape::Blast } else { Shape::Single };
        let quarters = if empowered { 6 } else { 4 };
        let amp = self.character_state[actor].amplification
            + if self.rune_state.is_some() { self.rune_basic_amp(actor) } else { 0 };
        self.status_edit(actor, actor, "status.removed", None, |b| {
            b.character_state[actor].amplification = 0;
        });
        let target = self.rating_target(actor, shape);
        let hits = self.character_attack(actor, Strike { damage: Damage::Physical, shape, quarters }, target, u32::from(quarters), amp, true);
        if self.rune_state.is_some() { self.rune_basic_end(actor, hits); }
        if empowered {
            self.heal(actor, actor, rounded(i64::from(self.prep.units[actor].hp) * 20, 100));
        }
        self.energy(actor, if empowered { 20 } else { 10 });
        self.change_sp(self.prep.side(actor), 1, actor);
    }

    pub(super) fn hunter_battle_cry(&mut self, actor: usize) {
        for target in self.prep.range(1 - self.prep.side(actor)) {
            if self.units[target].hp <= 0 || self.is_immune(target) { continue; }
            self.status_grant(actor, target, "hunter.taunt", |b| {
                let extra = &mut b.character_state[target].extra;
                extra.taunt = 2;
                extra.taunt_turn = b.units[target].turns;
                extra.taunt_source = Some(actor);
                extra.taunt_chance = 50;
            });
        }
        self.redirect_start(actor, 2, 25);
        // Store damage during the field and release 50% as physical AoE.
        self.kinetic_full_aoe(actor, 2, 50, Damage::Physical);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{reference_unit, Prepared};

    fn battle_prep() -> Prepared {
        let hunter = Character::Hunter.spec().unwrap();
        let unit = crate::UnitSpec { hp: 1000, crit_quarters: 0, ..reference_unit() };
        Prepared::new(&[hunter, unit], &[unit], 200).unwrap()
            .with_characters(&[Character::Hunter, Character::Generic, Character::Generic]).unwrap()
    }

    #[test]
    fn no_guard_max_hp_includes_rune_stats_in_either_preparation_order() {
        use crate::{Rune, RuneSet, RuneStat};
        let hunter = Character::Hunter.spec().unwrap();
        let enemy = reference_unit();
        let rune = Rune { set: RuneSet::Thorns, stats: [
            RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense,
        ] };
        let chars = [Character::Hunter, Character::Generic];
        let gear = [vec![rune], vec![]];
        let base = Prepared::new(&[hunter], &[enemy], 100).unwrap();
        let named_first = base.clone().with_characters(&chars).unwrap().with_runes(&gear).unwrap();
        let gear_first = base.with_runes(&gear).unwrap().with_characters(&chars).unwrap();
        assert_eq!(named_first.units[0].hp, 160);
        assert_eq!(named_first.units, gear_first.units);
        let b = Battle::new(&named_first, 0, None);
        assert_eq!(b.units[0].hp, 160);
    }

    #[test]
    fn no_guard_converts_shields_and_caps_overflow() {
        let prep = battle_prep();
        let mut b = Battle::new(&prep, 0, None);
        let max = i64::from(prep.units[0].hp);
        b.gain_shield(1, 0, 30);
        assert_eq!(b.units[0].hp, max + 30);
        assert_eq!(b.units[0].shield, 0);
        b.gain_shield(1, 0, max * 3);
        assert_eq!(b.units[0].hp, max * 2);
        b.gain_shield(0, 1, 20);
        assert_eq!(b.units[1].shield, 20);
    }

    #[test]
    fn duality_empowers_basic_and_buffs_both_physical_damage() {
        let prep = battle_prep();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.hunter_duality(0);
        assert!(b.character_state[0].extra.hunter_empowered);
        assert_eq!(b.character_state[1].extra.hunter_duality, 2);
        assert_eq!(b.critical_chance(0), 48); // 8% x 1.50
        assert_eq!(b.hunter_duality_amp(0, Damage::Physical), 50);
        assert_eq!(b.hunter_duality_amp(1, Damage::Physical), 50);
        assert_eq!(b.hunter_duality_amp(1, Damage::Magical), 0);
        b.units[0].hp -= 20;
        let before = b.units[0].hp;
        b.hunter_basic(0);
        assert!(!b.character_state[0].extra.hunter_empowered);
        assert!(b.units[0].hp > before);
        b.units[1].turns = 1;
        b.extended_finish(1);
        assert_eq!(b.character_state[1].extra.hunter_crit, 1);
    }

    #[test]
    fn duality_increases_critical_damage_for_both_recipients() {
        use crate::{Rune, RuneSet, RuneStat};
        let prep = battle_prep();
        let gear = (0..4).map(|i| {
            let mut rune = Rune { set: RuneSet::Sharpness, stats: [
                RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense,
            ] };
            rune.stats.swap(0, i);
            rune
        }).collect();
        let prep = prep.with_runes(&[vec![], gear, vec![]]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.hunter_duality(0);
        assert_eq!(b.rune_critical_damage(0, 100), 225);
        assert_eq!(b.rune_critical_damage(1, 100), 300);
        b.units[1].turns = 1;
        b.extended_finish(1);
        b.units[1].turns = 2;
        b.extended_finish(1);
        b.units[1].turns = 3;
        b.extended_finish(1);
        assert_eq!(b.rune_critical_damage(1, 100), 225);
    }

    #[test]
    fn duality_fortifies_for_two_owner_turns() {
        let prep = battle_prep();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.hunter_duality(0);
        assert_eq!(b.hunter_fortified(0), 25);
        let before = b.units[0].hp;
        b.derived_damage(2, 0, 50, "status.corrosion.tick", super::super::DamageBasis {
            source_amount: 50, percent_quarters: 400, pool: 50,
        });
        assert_eq!(before - b.units[0].hp, 38);
        b.extended_finish(0);
        assert_eq!(b.hunter_fortified(0), 25);
        b.units[0].turns = 2;
        b.extended_finish(0);
        assert_eq!(b.hunter_fortified(0), 25);
        b.units[0].turns = 3;
        b.extended_finish(0);
        assert_eq!(b.hunter_fortified(0), 0);
    }

    #[test]
    fn battle_cry_protects_and_releases_kinetic() {
        let prep = battle_prep();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.hunter_battle_cry(0);
        assert_eq!(b.redirect_split(2, 1, 100), Some((0, 25)));
        assert_eq!(b.character_state[2].extra.taunt_chance, 50);
        b.derived_damage(2, 0, 50, "status.corrosion.tick", super::super::DamageBasis {
            source_amount: 50, percent_quarters: 400, pool: 50,
        });
        let before = b.units[2].hp;
        b.units[0].turns = 2;
        b.finish_turn(0).unwrap();
        b.units[0].turns = 3;
        b.finish_turn(0).unwrap();
        assert!(b.units[2].hp < before);
        assert!(b.redirect_split(2, 1, 100).is_none());
    }

    #[test]
    fn battle_cry_releases_full_amount_to_each_enemy() {
        let hunter = Character::Hunter.spec().unwrap();
        let enemy = crate::UnitSpec { hp: 1000, physical_defense: 0, ..reference_unit() };
        let prep = Prepared::new(&[hunter], &[enemy, enemy, enemy], 100).unwrap()
            .with_characters(&[Character::Hunter, Character::Generic, Character::Generic, Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.hunter_battle_cry(0);
        b.derived_damage(1, 0, 50, "status.corrosion.tick", super::super::DamageBasis {
            source_amount: 50, percent_quarters: 400, pool: 50,
        });
        b.units[0].turns = 2;
        b.finish_turn(0).unwrap();
        b.units[0].turns = 3;
        b.finish_turn(0).unwrap();
        assert_eq!([b.units[1].hp, b.units[2].hp, b.units[3].hp], [975; 3]);
    }

    #[test]
    fn hunter_combat_trace_matches_simulation() {
        let prep = battle_prep();
        for seed in 0..10 {
            let (result, events) = crate::detailed_trace(&prep, seed, "hunter");
            assert_eq!(result, crate::simulate(&prep, seed));
            crate::validate_trace(&events).unwrap();
        }
    }
}
