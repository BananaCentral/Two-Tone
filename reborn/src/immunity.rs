//! Source-defined protection against debuffs, including slows and taunts.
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
    fn immunity_allows_dots_and_stun_but_blocks_slow_and_delay() {
        let mut source = reference_unit();
        source.skill = Ability::Corrosion(1);
        let prep = Prepared::new(&[source], &[reference_unit()], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.grant_immunity(1, 1, 2);
        b.apply_corrosion(0, 1, 1);
        assert!(b.has_corrosion(1));
        b.speed_effect(0, 1, -80, 2).unwrap();
        assert!(b.speed_effects.is_empty());
        b.speed_effect(1, 1, 100, 2).unwrap();
        assert_eq!(b.speed_effects.len(), 1);
        b.ability(0, Ability::StunEnemy(1), true);
        assert_eq!(b.units[1].stunned, 1);
        b.ensure_timeline().unwrap();
        let before = b.trace_progress(1);
        b.ability(0, Ability::DelayEnemy(100), true);
        assert_eq!(b.trace_progress(1), before);
        assert!(b.is_immune(1));
        b.finish_turn(1).unwrap();
        assert!(b.is_immune(1));
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        assert!(b.is_immune(1));
        b.units[1].turns += 1;
        b.finish_turn(1).unwrap();
        assert!(!b.is_immune(1));
    }

    #[test]
    fn source_controls_duration_and_shorter_refresh_does_not_shorten() {
        let prep = Prepared::new(&[reference_unit()], &[reference_unit()], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.ability(0, Ability::ImmunitySelf(3), true);
        b.grant_immunity(1, 0, 1);
        assert_eq!(b.units[0].immunity, 3);
        b.cleanse(1, 0);
        assert!(b.is_immune(0));
    }

    #[test]
    fn immunity_allows_marks_and_dots_but_suppresses_vulnerability() {
        let allies = [Character::Aurora.spec().unwrap(), Character::Zero.spec().unwrap(),
            Character::Luna.spec().unwrap()];
        let mut target = Character::Dylan.spec().unwrap();
        target.hp = 1000;
        let enemies = [target];
        let prep = Prepared::new(&allies, &enemies, 100).unwrap()
            .with_characters(&[Character::Aurora, Character::Zero, Character::Luna, Character::Dylan]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.grant_immunity(3, 3, 2);
        b.extended_turn(0, true);
        b.extended_turn(1, true);
        b.extended_ultimate(0);
        b.character_turn(2);
        assert!(b.has_corrosion(3));
        assert!(b.has_character_marks(3));
        assert_eq!(b.aurora_vulnerability(3), 30);
        assert_eq!(b.vulnerability_tenths(3), 0);
        b.units[3].immunity = 0;
        assert!(b.vulnerability_tenths(3) >= 30);
    }

    #[test]
    fn immunity_blocks_taunt() {
        let mut target = Character::Dylan.spec().unwrap();
        target.hp = 1000;
        let prep = Prepared::new(&[Character::Logan.spec().unwrap()], &[target], 100).unwrap()
            .with_characters(&[Character::Logan, Character::Dylan]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.grant_immunity(1, 1, 2);
        b.extended_ultimate(0);
        let mut statuses = crate::trace::Statuses::new();
        b.extended_statuses(1, &mut statuses);
        assert!(!statuses.contains_key(&(1, "logan.taunt")));
    }

    #[test]
    fn immunity_suppresses_existing_shred_and_blocks_new_shred() {
        let mut target = Character::Dylan.spec().unwrap();
        target.hp = 1000;
        target.magical_defense = 20;
        let prep = Prepared::new(&[Character::Lily.spec().unwrap()], &[target], 100).unwrap()
            .with_characters(&[Character::Lily, Character::Dylan]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        let before = b.effective_defense(0, 1).magical_defense;
        b.extended_turn(0, true);
        let shredded = b.effective_defense(0, 1).magical_defense;
        assert!(shredded < before);
        b.grant_immunity(1, 1, 2);
        assert_eq!(b.effective_defense(0, 1).magical_defense, before);
        b.extended_turn(0, true);
        assert_eq!(b.effective_defense(0, 1).magical_defense, before);
        b.units[1].immunity = 0;
        assert_eq!(b.effective_defense(0, 1).magical_defense, shredded);
    }
}
