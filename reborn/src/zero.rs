//! Mesh shield attribution and Zero's Filter.
use super::{Battle, Character};

impl Battle<'_, '_> {
    /// Filter affects DoTs from every source while Zero is alive.
    pub(super) fn dot_cap(&self, base: u8) -> u8 {
        if (0..self.prep.units.len())
            .any(|i| self.prep.characters[i] == Character::Zero && self.units[i].hp > 0)
        {
            base.saturating_mul(2)
        } else {
            base
        }
    }

    pub(super) fn dot_applied(&mut self) {
        for i in 0..self.prep.units.len() {
            if self.prep.characters[i] == Character::Zero && self.units[i].hp > 0 {
                self.character_state[i].extra.filter =
                    (self.character_state[i].extra.filter + 1).min(10);
            }
        }
    }

    pub(super) fn mesh_reconcile(&mut self, target: usize) {
        let extra = &mut self.character_state[target].extra;
        extra.mesh = extra.mesh.min(self.units[target].shield);
        if extra.mesh == 0 {
            extra.mesh_source = None;
        }
    }

    pub(super) fn mesh_on_attack(&mut self, attacker: usize, target: usize, absorbed: i64) {
        let mesh = self.character_state[target].extra;
        self.mesh_reconcile(target);
        if absorbed > 0 && mesh.mesh > 0 {
            if let Some(source) = mesh.mesh_source {
                if self.prep.characters[source] == Character::Zero {
                    self.apply_corrosion(source, attacker, 1);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Prepared;

    fn setup() -> Prepared {
        let zero = Character::Zero.spec().unwrap();
        let other = Character::Soul.spec().unwrap();
        let mut enemy = other;
        enemy.hp = 1000;
        enemy.magical_defense = 0;
        Prepared::new(&[zero, other], &[enemy], 100)
            .unwrap()
            .with_characters(&[Character::Zero, Character::Soul, Character::Generic])
            .unwrap()
    }

    #[test]
    fn stats_filter_and_doubled_cap() {
        let prep = setup();
        let spec = prep.units[0];
        assert_eq!(
            (
                spec.hp,
                spec.attack,
                spec.physical_defense,
                spec.magical_defense,
                spec.speed,
                spec.crit_quarters
            ),
            (80, 20, 3, 3, 32, 48)
        );
        let mut b = Battle::new(&prep, 0, None);
        for _ in 0..12 {
            b.apply_corrosion(0, 2, 2);
        }
        assert_eq!(b.character_state[0].extra.filter, 10);
        assert_eq!(b.effective_attack(0), 25);
        // Another application at the cap refreshes without increasing stacks.
        b.apply_corrosion(0, 2, 1);
        b.tick_corrosion(2);
        assert_eq!(b.units[2].hp, i64::from(prep.units[2].hp) - 100);
    }

    #[test]
    fn screening_uses_distributed_125_percent() {
        assert!(matches!(
            Character::Zero.spec().unwrap().ultimate,
            super::super::Ability::Strike(super::super::Strike {
                damage: super::super::Damage::Magical,
                shape: super::super::Shape::Aoe,
                quarters: 5,
                distributed: true,
            })
        ));
    }

    #[test]
    fn other_sources_gain_doubled_dot_cap_and_grant_filter() {
        let zero = Character::Zero.spec().unwrap();
        let aurora = Character::Aurora.spec().unwrap();
        let mut target = Character::Soul.spec().unwrap();
        target.hp = 1000;
        let prep = Prepared::new(&[zero, target], &[aurora], 100)
            .unwrap()
            .with_characters(&[Character::Zero, Character::Soul, Character::Aurora])
            .unwrap();
        let mut b = Battle::new(&prep, 0, None);
        for _ in 0..15 {
            b.character_state[2].extra.veil = 3;
            b.extended_turn(2, true);
        }
        assert_eq!(b.character_state[1].extra.glow, 15);
        assert_eq!(b.character_state[0].extra.filter, 10);
        b.units[0].hp = 0;
        assert_eq!(b.dot_cap(10), 10);
    }

    #[test]
    fn mesh_reacts_while_other_shields_remain() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.extended_turn(0, true);
        assert_eq!(b.units[1].shield, 12);
        assert_eq!(b.character_state[1].extra.mesh, 12);
        b.units[1].shield += 20;
        b.units[1].shield -= 5;
        b.mesh_on_attack(2, 1, 5);
        assert_eq!(b.character_state[1].extra.mesh, 12);
        assert_eq!(b.character_state[0].extra.filter, 1);
        b.units[1].shield = 0;
        b.mesh_on_attack(2, 1, 27);
        assert_eq!(b.character_state[1].extra.mesh, 0);
        assert_eq!(b.character_state[0].extra.filter, 2);
        b.units[1].shield = 10;
        b.mesh_on_attack(2, 1, 3);
        assert_eq!(b.character_state[0].extra.filter, 2);
    }

    #[test]
    fn trace_and_simulation_agree() {
        let prep = setup();
        for seed in 0..20 {
            let (result, rows) = crate::detailed_trace(&prep, seed, "zero-test");
            assert_eq!(result, crate::simulate(&prep, seed));
            assert!(
                crate::validate_trace(&rows).is_ok(),
                "{:?}",
                crate::validate_trace(&rows)
            );
        }
    }
}
