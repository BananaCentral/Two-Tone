//! Autumn's Dew, Serene Grace and Rally.
use super::{rounded, Battle, Character, Damage, Shape, Strike};

impl Battle<'_, '_> {
    /// Each party member can trigger Dew once per turn.
    pub(super) fn autumn_dew(&mut self, attacker: usize, target: Option<usize>) {
        if self.units[attacker].hp <= 0 || self.prep.characters[attacker] == Character::Autumn { return; }
        let side = self.prep.side(attacker);
        if target.is_some_and(|t| self.prep.side(t) == side) { return; }
        for autumn in self.prep.range(side) {
            if self.prep.characters[autumn] != Character::Autumn
                || self.units[autumn].hp <= 0 || self.character_state[autumn].extra.dew == 0
            { continue; }
            let turn = self.opportunity;
            let bit = 1u64 << attacker;
            let extra = &mut self.character_state[autumn].extra;
            if extra.dew_turn != turn {
                extra.dew_turn = turn;
                extra.dew_members = 0;
            }
            if extra.dew_members & bit != 0 { continue; }
            extra.dew_members |= bit;
            self.status_edit(autumn, autumn, "status.ticked", None, |b| {
                b.character_state[autumn].extra.dew -= 1;
            });
            let healing = rounded(i64::from(self.prep.units[attacker].hp) * 5, 100);
            self.heal(autumn, attacker, healing);
            if self.speed_effect(autumn, attacker, 100, 2).is_none() {
                self.timing_error = true;
            }
        }
    }

    pub(super) fn autumn_serene_grace(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        self.change_sp(side, -1, actor);
        if self.rune_state.is_some() { self.rune_skill_begin(actor); }
        self.character_state[actor].extra.serene_turn = Some(self.units[actor].turns);
        // Center the blast on Autumn. Adjacent formation slots are included.
        for i in self.prep.range(side) {
            if self.units[i].hp <= 0 || i.abs_diff(actor) > 1 { continue; }
            self.heal(actor, i, rounded(i64::from(self.prep.units[i].hp) * 10, 100));
            self.status_grant(actor, i, "autumn.attack", |b| {
                b.character_state[i].extra.autumn_attack = 2;
                b.character_state[i].extra.autumn_attack_turn = b.units[i].turns;
            });
            if i != actor && self.rune_state.is_some() { self.rune_unity(actor); }
        }
        self.energy(actor, 20);
    }

    pub(super) fn autumn_empowered_basic(&mut self, actor: usize) {
        let side = self.prep.side(actor);
        self.character_state[actor].extra.serene_turn = None;
        let amp = self.character_state[actor].amplification
            + if self.rune_state.is_some() { self.rune_basic_amp(actor) } else { 0 };
        self.status_edit(actor, actor, "status.removed", None, |b| {
            b.character_state[actor].amplification = 0;
        });
        let hits = self.character_attack(actor,
            Strike { damage: Damage::True, shape: Shape::Aoe, quarters: 4 },
            None, 4, amp, true);
        if self.rune_state.is_some() { self.rune_basic_end(actor, hits); }
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 {
                self.heal(actor, i, rounded(i64::from(self.prep.units[i].hp) * 5, 100));
                self.cleanse(actor, i);
            }
        }
        // Empowered Basics grant neither Energy nor a Skill Point.
    }

    pub(super) fn autumn_rally(&mut self, actor: usize) {
        self.status_grant(actor, actor, "autumn.dew", |b| {
            b.character_state[actor].extra.dew = 5;
        });
        for i in self.prep.range(self.prep.side(actor)) {
            if self.units[i].hp <= 0 { continue; }
            self.heal(actor, i, rounded(i64::from(self.prep.units[i].hp) * 10, 100));
            self.change_energy(i, 10, actor);
            self.grant_immunity(actor, i, 2);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Prepared;

    fn setup() -> Prepared {
        let allies = [Character::Autumn, Character::Luna, Character::Dylan];
        let mut enemy = Character::Logan.spec().unwrap();
        enemy.hp = 10000;
        Prepared::new(&allies.map(|c| c.spec().unwrap()), &[enemy], 100).unwrap()
            .with_characters(&[Character::Autumn, Character::Luna, Character::Dylan, Character::Logan]).unwrap()
    }

    #[test]
    fn dew_heals_only_the_attacker_and_spends_one_charge() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].hp -= 20;
        b.units[1].hp -= 20;
        let before = b.units[1].hp;
        b.autumn_dew(1, Some(3));
        assert_eq!(b.units[1].hp, before + 6);
        assert_eq!(b.units[0].hp, 76);
        assert_eq!(b.character_state[0].extra.dew, 4);
        assert_eq!(b.current_speed(1), 35);
        for _ in 0..6 { b.autumn_dew(1, Some(3)); }
        assert_eq!(b.character_state[0].extra.dew, 4);
        b.autumn_dew(2, Some(3));
        assert_eq!(b.character_state[0].extra.dew, 3);
        b.opportunity += 1;
        b.autumn_dew(1, Some(3));
        assert_eq!(b.character_state[0].extra.dew, 2);
    }

    #[test]
    fn empowered_basic_heals_each_recipient_using_their_own_max_hp() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].hp = 50;
        b.units[1].hp = 60;
        b.units[2].hp = 20;
        b.autumn_empowered_basic(0);
        assert_eq!(b.units[0].hp, 55);
        assert_eq!(b.units[1].hp, 66);
        assert_eq!(b.units[2].hp, 22);
    }

    #[test]
    fn autumn_cannot_trigger_dew_and_rally_refills_it() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].hp -= 20;
        b.autumn_dew(0, Some(3));
        b.autumn_dew(0, None);
        assert_eq!(b.character_state[0].extra.dew, 5);
        assert_eq!(b.units[0].hp, 76);
        assert_eq!(b.current_speed(0), 60);
        b.autumn_dew(1, Some(3));
        b.character_state[0].extra.dew = 0;
        b.autumn_rally(0);
        assert_eq!(b.character_state[0].extra.dew, 5);
        // Refilling charges does not reset an ally's once-per-turn trigger.
        b.autumn_dew(1, Some(3));
        assert_eq!(b.character_state[0].extra.dew, 5);
        b.opportunity += 1;
        b.autumn_dew(1, Some(3));
        assert_eq!(b.character_state[0].extra.dew, 4);
    }

    #[test]
    fn serene_grace_empowers_only_the_next_turn_and_rally_grants_immunity() {
        let prep = setup();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.autumn_serene_grace(0);
        assert_eq!(b.character_state[0].extra.serene_turn, Some(1));
        assert_eq!(b.effective_attack(1), 25);
        assert_eq!(b.effective_attack(2), 36);
        b.units[0].turns = 2;
        let sp = b.sp[0];
        let energy = b.units[0].energy;
        b.extended_basic(0);
        assert_eq!(b.sp[0], sp);
        assert_eq!(b.units[0].energy, energy);
        assert_eq!(b.character_state[0].extra.serene_turn, None);
        b.autumn_rally(0);
        for i in 0..3 { assert!(b.is_immune(i)); }
    }

    #[test]
    fn autumn_trace_matches_simulation() {
        let prep = setup();
        for seed in 0..20 {
            let (result, rows) = crate::detailed_trace(&prep, seed, "autumn");
            assert_eq!(result, crate::simulate(&prep, seed));
            assert!(crate::validate_trace(&rows).is_ok(), "{:?}", crate::validate_trace(&rows));
        }
    }
}
