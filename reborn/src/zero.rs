//! Zero's Filter and Screening field, and shared Cleanse resolution.
use super::{emit, Battle, Character, Event};

impl Battle<'_, '_> {
    pub(super) fn dot_cap(&self, source: usize, base: u8) -> u8 {
        if self.prep.range(self.prep.side(source))
            .any(|i| self.prep.characters[i] == Character::Zero && self.units[i].hp > 0)
        {
            base.saturating_add(base.div_ceil(2))
        } else {
            base
        }
    }

    /// Screening affects applications to enemies of the field owner, regardless
    /// of the source of the DoT. Multiple fields do not multiply each other.
    pub(super) fn dot_stacks(&self, target: usize, count: u8) -> u8 {
        if self.prep.range(1 - self.prep.side(target)).any(|i|
            self.prep.characters[i] == Character::Zero && self.units[i].hp > 0
                && self.character_state[i].extra.field > 0)
        {
            count.saturating_mul(2)
        } else {
            count
        }
    }

    pub(super) fn cleanse(&mut self, source: usize, target: usize) {
        if self.units[target].hp <= 0 {
            return;
        }
        self.effect(source, target, "status.cleanse", 0);
        if self.units[target].stunned > 0 {
            self.units[target].stunned = 0;
            self.units[target].stun_source = None;
            emit(&mut self.trace, Event::StunRemoved { source, target });
        }
        let mut speed_changed = false;
        for i in 0..self.speed_effects.len() {
            let effect = self.speed_effects[i];
            if effect.target == target && effect.percent_quarters < 0 {
                self.trace_speed_status(effect, "status.removed", effect.percent_quarters);
                speed_changed = true;
            }
        }
        if speed_changed {
            self.speed_effects.retain(|e| e.target != target || e.percent_quarters >= 0);
            if self.update_speed(target).is_none() {
                self.timing_error = true;
            }
        }
        self.clear_corrosion(target);
        self.clear_enemy_debuffs(target);
        self.clear_character_marks(source, target);
        self.clear_extended_debuffs(source, target);
    }


}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Ability, Damage, Prepared, Shape, Strike};

    fn setup() -> Prepared {
        let zero = Character::Zero.spec().unwrap();
        let aurora = Character::Aurora.spec().unwrap();
        let mut target = Character::Soul.spec().unwrap();
        target.hp = 1000;
        target.magical_defense = 0;
        Prepared::new(&[zero, aurora], &[target], 100).unwrap()
            .with_characters(&[Character::Zero, Character::Aurora, Character::Soul]).unwrap()
    }

    #[test]
    fn filter_and_screening_apply_to_allied_dots() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.dot_cap(0, 10), 15);
        assert_eq!(b.dot_cap(1, 10), 15);
        assert_eq!(b.dot_cap(2, 10), 10);
        assert_eq!(b.dot_stacks(2, 2), 2);
        b.extended_ultimate(0);
        assert_eq!(b.dot_stacks(2, 2), 4);
        assert_eq!(b.dot_stacks(1, 2), 2);
        b.extended_finish(0);
        b.units[0].turns += 1;
        b.extended_finish(0);
        b.units[0].turns += 1;
        b.extended_finish(0);
        assert_eq!(b.dot_stacks(2, 1), 1);
        b.units[0].hp = 0;
        assert_eq!(b.dot_cap(1, 10), 10);
    }

    #[test]
    fn zero_specs_and_attacks_apply_corrosion() {
        let prep = setup();
        let spec = Character::Zero.spec().unwrap();
        assert!(matches!(spec.basic, Ability::Strike(Strike {
            damage: Damage::Magical, shape: Shape::Aoe, quarters: 3
        })));
        assert!(matches!(spec.skill, Ability::Strike(Strike { quarters: 5, .. })));
        assert!(matches!(spec.ultimate, Ability::Strike(Strike { quarters: 7, .. })));
        assert_eq!(spec.ultimate_cost, 80);
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.units[0].energy, 32);
        b.extended_turn(0, true);
        assert!(b.has_corrosion(2));
        b.clear_corrosion(2);
        b.extended_ultimate(0);
        assert!(b.has_corrosion(2));
        assert_eq!(b.dot_stacks(2, 1), 2);
        b.clear_corrosion(2);
        b.extended_basic(0);
        assert!(b.has_corrosion(2));
    }

    #[test]
    fn zero_trace_matches_simulation() {
        let prep = setup();
        for seed in 0..20 {
            let (result, rows) = crate::detailed_trace(&prep, seed, "zero-screening");
            assert_eq!(result, crate::simulate(&prep, seed));
            assert!(crate::validate_trace(&rows).is_ok(), "{:?}", crate::validate_trace(&rows));
        }
    }
}
