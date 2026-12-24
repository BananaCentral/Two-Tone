//! Filter and Mesh interactions for Zero.
use super::{Battle, Character};

impl Battle<'_, '_> {
    pub(super) fn dot_cap(&self, source: usize, base: u8) -> u8 {
        if self
            .prep
            .range(self.prep.side(source))
            .any(|i| self.prep.characters[i] == Character::Zero && self.units[i].hp > 0)
        {
            // Round a 50% increase to the nearest whole stack.
            base.saturating_add(base.div_ceil(2))
        } else {
            base
        }
    }

    pub(super) fn dot_stacks(&self, target: usize, count: u8) -> u8 {
        if self.character_state[target].extra.mesh > 0 {
            count.saturating_mul(2)
        } else {
            count
        }
    }

    pub(super) fn dot_applied(&mut self, source: usize) {
        if self.prep.characters[source] == Character::Zero
            && self.units[source].hp > 0
            && self.character_state[source].extra.filter < 10
        {
            self.status_grant(source, source, "zero.filter", |b| {
                b.character_state[source].extra.filter += 1;
            });
        }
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
        Prepared::new(&[zero, aurora], &[target], 100)
            .unwrap()
            .with_characters(&[Character::Zero, Character::Aurora, Character::Soul])
            .unwrap()
    }

    #[test]
    fn filter_scopes_caps_and_attack_to_allies() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        assert_eq!(b.dot_cap(0, 10), 15);
        assert_eq!(b.dot_cap(1, 10), 15);
        assert_eq!(b.dot_cap(2, 10), 10);
        b.dot_applied(1);
        assert_eq!(b.character_state[0].extra.filter, 0);
        for _ in 0..12 {
            b.dot_applied(0);
        }
        assert_eq!(b.character_state[0].extra.filter, 10);
        assert_eq!(b.effective_attack(0), 24);
    }

    #[test]
    fn mesh_marks_enemies_and_doubles_allied_dot_applications() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.extended_turn(0, true);
        assert_eq!(b.character_state[2].extra.mesh, 2);
        assert_eq!(b.dot_stacks(2, 2), 4);
        b.apply_corrosion(1, 2, 2);
        // Verify damage from four stacks using the source's Attack.
        let hp = b.units[2].hp;
        b.tick_corrosion(2);
        assert!(b.units[2].hp < hp);
        b.extended_finish(2);
        b.units[2].turns += 1;
        b.extended_finish(2);
        b.units[2].turns += 1;
        b.extended_finish(2);
        assert_eq!(b.dot_stacks(2, 2), 2);
    }

    #[test]
    fn screening_and_mesh_specs() {
        let s = Character::Zero.spec().unwrap();
        assert!(matches!(
            s.skill,
            Ability::Strike(Strike {
                damage: Damage::Magical,
                shape: Shape::Aoe,
                quarters: 3,
                distributed: true
            })
        ));
        assert!(matches!(
            s.ultimate,
            Ability::Strike(Strike {
                quarters: 5,
                distributed: true,
                ..
            })
        ));
        assert_eq!(s.ultimate_cost, 80);
    }

    #[test]
    fn trace_matches_simulation() {
        let prep = setup();
        for seed in 0..20 {
            let (result, rows) = crate::detailed_trace(&prep, seed, "zero-mesh");
            assert_eq!(result, crate::simulate(&prep, seed));
            assert!(
                crate::validate_trace(&rows).is_ok(),
                "{:?}",
                crate::validate_trace(&rows)
            );
        }
    }
}
