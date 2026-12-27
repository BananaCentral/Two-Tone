//! Source-defined protection against new debuffs.
use super::Battle;

impl Battle<'_, '_> {
    #[inline]
    pub(super) fn is_immune(&self, target: usize) -> bool {
        self.units[target].immunity > 0
    }

    pub(super) fn grant_immunity(&mut self, source: usize, target: usize, turns: u8) {
        if turns == 0 || self.units[target].hp <= 0 { return; }
        // Reapplication can extend protection but never shorten it.
        if turns < self.units[target].immunity { return; }
        self.status_grant(source, target, "status.immunity", |b| {
            b.units[target].immunity = turns;
            b.units[target].immunity_applied_on_turn = b.units[target].turns;
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Ability, Character, Prepared, reference_unit};

    #[test]
    fn immunity_blocks_new_debuffs_and_expires_on_target_turns() {
        let mut source = reference_unit();
        source.skill = Ability::Corrosion(1);
        let prep = Prepared::new(&[source], &[reference_unit()], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(0, 1, 1);
        assert!(b.has_corrosion(1));
        b.grant_immunity(1, 1, 2);
        b.apply_corrosion(0, 1, 1);
        assert!(b.has_corrosion(1)); // Existing DoTs remain.
        b.speed_effect(0, 1, -80, 2).unwrap();
        assert!(b.speed_effects.is_empty());
        b.ability(0, Ability::StunEnemy(1), true);
        assert_eq!(b.units[1].stunned, 0);
        b.ability(0, Ability::DelayEnemy(100), true);
        b.speed_effect(1, 1, 100, 2).unwrap();
        assert_eq!(b.speed_effects.len(), 1); // Buffs still work.
        b.finish_turn(1).unwrap();
        assert!(b.is_immune(1));
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        assert!(b.is_immune(1));
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        assert!(!b.is_immune(1));
        b.ability(0, Ability::StunEnemy(1), true);
        assert_eq!(b.units[1].stunned, 1);
    }

    #[test]
    fn source_controls_duration_and_shorter_refresh_does_not_shorten() {
        let prep = Prepared::new(&[reference_unit()], &[reference_unit()], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.ability(0, Ability::ImmunitySelf(3), true);
        b.grant_immunity(1, 0, 1);
        assert_eq!(b.units[0].immunity, 3);
        b.clear_corrosion(0);
        assert!(b.is_immune(0));
    }

    #[test]
    fn immunity_blocks_character_marks_and_dot_applications() {
        let allies = [Character::Aurora.spec().unwrap(), Character::Zero.spec().unwrap(),
            Character::Luna.spec().unwrap()];
        let enemies = [Character::Dylan.spec().unwrap()];
        let prep = Prepared::new(&allies, &enemies, 100).unwrap()
            .with_characters(&[Character::Aurora, Character::Zero, Character::Luna, Character::Dylan]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.grant_immunity(3, 3, 2);
        b.extended_turn(0, true);
        b.extended_turn(1, true);
        b.character_ultimate(2);
        assert!(!b.has_corrosion(3));
        assert!(!b.has_character_marks(3));
    }
}
