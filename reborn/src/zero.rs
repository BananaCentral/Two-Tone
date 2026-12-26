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

    fn has_cleansable(&self, target: usize) -> bool {
        self.units[target].stunned > 0
            || self.speed_effects.iter().any(|e| e.target == target && e.percent_quarters < 0)
            || self.has_corrosion(target)
            || self.has_enemy_debuffs(target)
            || self.has_character_marks(target)
            || self.has_extended_debuffs(target)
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

    pub(super) fn mesh_target(&mut self, actor: usize) -> Option<usize> {
        let side = self.prep.side(actor);
        // Prefer removing harmful effects, then avoid refreshing Mesh unnecessarily.
        // Attack breaks ties in favor of an offensive ally.
        let mut best = None;
        let mut choices = [0; super::MAX_TEAM];
        let mut count = 0;
        for i in self.prep.range(side) {
            if self.units[i].hp <= 0 { continue; }
            let boosted = self.character_state[i].extra.mesh_crit > 0;
            let can_crit = self.prep.units[i].crit_quarters > 0
                && self.prep.characters[i] != Character::Aurora;
            let score = (self.has_cleansable(i), !boosted, can_crit, self.prep.units[i].attack);
            if best.is_none_or(|old| score > old) {
                best = Some(score);
                count = 0;
            }
            if best == Some(score) {
                choices[count] = i;
                count += 1;
            }
        }
        (count > 0).then(|| choices[self.target_rng.below(count as u64) as usize])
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
        b.apply_corrosion(1, 2, 2);
        b.tick_corrosion(2);
        b.extended_finish(0);
        assert_eq!(b.dot_stacks(2, 1), 2);
        b.units[0].turns += 1;
        b.extended_finish(0);
        b.units[0].turns += 1;
        b.extended_finish(0);
        assert_eq!(b.dot_stacks(2, 1), 1);
        b.units[0].hp = 0;
        assert_eq!(b.dot_cap(1, 10), 10);
    }

    #[test]
    fn mesh_cleanses_and_boosts_one_ally() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(2, 1, 3);
        b.units[1].stunned = 1;
        b.units[1].stun_source = Some(2);
        let initial_speed = b.current_speed(1);
        b.speed_effect(2, 1, -100, 2).unwrap();
        b.extended_turn(0, true);
        assert!(!b.has_cleansable(1));
        assert_eq!(b.units[1].stunned, 0);
        assert_eq!(b.current_speed(1), initial_speed);
        assert_eq!(b.character_state[1].extra.mesh_crit, 2);
        assert!(!b.has_corrosion(1));
    }

    #[test]
    fn zero_starts_at_eighty_percent_energy() {
        let prep = setup();
        let b = Battle::new(&prep, 0, None);
        assert_eq!(b.units[0].energy, 64);
        assert_eq!(b.units[1].energy, 40);
        assert_eq!(b.units[2].energy, 40);
    }

    #[test]
    fn screening_boosts_speed_temporarily_and_mesh_increases_crit_stat() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.current_speed(0), 32);
        assert_eq!(b.current_speed(1), 48);
        assert_eq!(b.current_speed(2), prep.units[2].speed);
        assert_eq!(prep.rate(0), super::super::speed_rate(32));
        b.extended_ultimate(0);
        assert_eq!(b.current_speed(0), 40);
        assert_eq!(b.current_speed(1), 60);
        b.speed_effect(2, 0, -100, 2).unwrap();
        assert_eq!(b.current_speed(0), 32);
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        assert_eq!(b.current_speed(1), 48);

        let mut b = Battle::new(&prep, 0, None);
        b.extended_turn(0, true);
        // Zero is the only ally with a critical stat in this setup.
        assert_eq!(b.critical_chance(0), 72); // 12% -> 18%
        b.units[0].turns += 1;
        b.extended_finish(0);
        assert_eq!(b.critical_chance(0), 72);
        b.units[0].turns += 1;
        b.extended_finish(0);
        assert_eq!(b.critical_chance(0), 48);
    }

    #[test]
    fn zero_specs_and_trace_match() {
        let s = Character::Zero.spec().unwrap();
        assert!(matches!(s.basic, Ability::Strike(Strike {
            damage: Damage::Magical, shape: Shape::Aoe, quarters: 1, distributed: true
        })));
        assert!(matches!(s.ultimate, Ability::Strike(Strike { quarters: 5, .. })));
        assert_eq!(s.ultimate_cost, 80);
        let prep = setup();
        for seed in 0..20 {
            let (result, rows) = crate::detailed_trace(&prep, seed, "zero-screening");
            assert_eq!(result, crate::simulate(&prep, seed));
            assert!(crate::validate_trace(&rows).is_ok(), "{:?}", crate::validate_trace(&rows));
        }
    }
}
