//! Source-configured protection of other allies.

use super::{emit, rounded, Battle, DamageBasis, Event, MAX_UNITS};

#[derive(Clone, Copy)]
pub(super) struct Active {
    remaining: u8,
    percent: u8,
    applied_turn: u32,
}

impl Battle<'_, '_> {
    pub(super) fn redirect_status(&self, actor: usize, out: &mut super::trace::Statuses) {
        if let Some(effect) = self.redirect.as_ref().and_then(|s| s[actor]) {
            out.insert((actor, "status.redirect"), (i64::from(effect.remaining), u32::from(effect.remaining)));
        }
    }

    pub(super) fn redirect_start(&mut self, actor: usize, turns: u8, percent: u8) {
        if turns == 0 || percent == 0 || percent > 100 { return; }
        if self.redirect.is_none() { self.redirect = Some(Box::new([None; MAX_UNITS])); }
        self.status_grant(actor, actor, "status.redirect", |b| {
            b.redirect.as_mut().unwrap()[actor] = Some(Active {
                remaining: turns, percent, applied_turn: b.units[actor].turns,
            });
        });
    }

    /// Split after mitigation and before shields. Multiple protectors use
    /// formation order. A protector cannot redirect damage to itself.
    pub(super) fn redirect_split(&self, source: usize, target: usize, damage: i64) -> Option<(usize, i64)> {
        if damage <= 0 || self.prep.side(source) == self.prep.side(target) { return None; }
        let state = self.redirect.as_ref()?;
        for protector in self.prep.range(self.prep.side(target)) {
            if protector == target || self.units[protector].hp <= 0 { continue; }
            if let Some(effect) = state[protector] {
                let amount = rounded(damage * i64::from(effect.percent), 100).min(damage);
                if amount > 0 { return Some((protector, amount)); }
            }
        }
        None
    }

    /// Transfer the already mitigated amount through the protector's shield
    /// and HP. Transfers do not trigger another Redirect or attack reactions.
    pub(super) fn redirect_transfer(&mut self, source: usize, protector: usize, amount: i64) {
        if self.units[protector].hp <= 0 { return; }
        emit(&mut self.trace, Event::ActionStarted { source, mechanic: "redirect.transfer" });
        let shield_before = self.units[protector].shield;
        let hp_before = self.units[protector].hp;
        let absorbed = shield_before.min(amount);
        let lost = hp_before.min(amount - absorbed);
        self.units[protector].shield -= absorbed;
        self.units[protector].hp -= lost;
        self.kinetic_store(protector, lost);
        emit(&mut self.trace, Event::DerivedDamage {
            source, target: protector, effect: "redirect.transfer", hp_lost: lost,
            hp_before, final_damage: amount, absorbed,
            basis: Some(DamageBasis { source_amount: amount, percent_quarters: 400, pool: amount }),
            critical: false,
        });
        self.trace_shield_change(source, protector, shield_before, self.units[protector].shield);
        if self.units[protector].hp == 0 {
            self.extended_death(protector);
            emit(&mut self.trace, Event::Knockout { source, target: protector, hp_before });
        }
        emit(&mut self.trace, Event::ActionFinished);
    }

    pub(super) fn redirect_finish(&mut self, actor: usize) {
        let Some(mut effect) = self.redirect.as_ref().and_then(|s| s[actor]) else { return };
        if self.units[actor].hp <= 0 {
            self.redirect.as_mut().unwrap()[actor] = None;
            return;
        }
        if effect.applied_turn >= self.units[actor].turns { return; }
        effect.remaining -= 1;
        self.status_edit(actor, actor, "status.ticked", None, |b| {
            b.redirect.as_mut().unwrap()[actor] = (effect.remaining > 0).then_some(effect);
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{reference_unit, Ability, Damage, Prepared, Shape, Strike};

    #[test]
    fn splits_before_shields_and_expires_on_protector_turns() {
        let unit = crate::UnitSpec { hp: 1000, attack: 100, crit_quarters: 0, ..reference_unit() };
        let prep = Prepared::new(&[unit, unit], &[unit], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.units[0].turns = 1;
        b.ability(0, Ability::Redirect { turns: 2, percent: 40 }, false);
        b.units[0].shield = 15;
        b.units[1].shield = 20;
        let strike = Strike { damage: Damage::True, shape: Shape::Single, quarters: 4 };
        b.resolve_targets(2, strike, &[1], 4, 0);
        assert_eq!(b.units[1].hp, 960); // 60 incoming, 20 shield
        assert_eq!(b.units[0].hp, 975); // 40 redirected, 15 shield
        b.finish_turn(0).unwrap();
        assert!(b.redirect_split(2, 1, 100).is_some());
        b.units[0].turns = 2;
        b.finish_turn(0).unwrap();
        b.units[0].turns = 3;
        b.finish_turn(0).unwrap();
        assert!(b.redirect_split(2, 1, 100).is_none());
    }

    #[test]
    fn derived_damage_redirects_without_chaining() {
        let unit = crate::UnitSpec { hp: 1000, ..reference_unit() };
        let prep = Prepared::new(&[unit, unit, unit], &[unit], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.redirect_start(0, 2, 50);
        b.redirect_start(1, 2, 50);
        b.kinetic_start(0, 2, 100, Damage::True, Shape::Single);
        b.derived_damage(3, 2, 80, "status.corrosion.tick", DamageBasis {
            source_amount: 80, percent_quarters: 400, pool: 80,
        });
        assert_eq!(b.units[0].hp, 960);
        assert_eq!(b.units[1].hp, 1000);
        assert_eq!(b.units[2].hp, 960);
        assert_eq!(b.redirect_split(3, 0, 100), Some((1, 50)));
        assert!(b.redirect_split(1, 2, 100).is_none());
    }

    #[test]
    fn combat_trace_validates_with_redirect() {
        let unit = crate::UnitSpec { hp: 1000, ..reference_unit() };
        let mut protector = unit;
        protector.skill = Ability::Redirect { turns: 3, percent: 50 };
        let prep = Prepared::new(&[protector, unit], &[unit], 100).unwrap();
        let (result, events) = crate::detailed_trace(&prep, 42, "redirect-test");
        assert_eq!(result, crate::simulate(&prep, 42));
        assert!(events.iter().any(|event| event.mechanic_id == "redirect.transfer"));
        crate::validate_trace(&events).unwrap();
    }

    #[test]
    fn validates_source_parameters() {
        let unit = reference_unit();
        let mut invalid = unit;
        invalid.skill = Ability::Redirect { turns: 1, percent: 101 };
        assert!(Prepared::new(&[invalid], &[unit], 100).is_err());
        invalid.skill = Ability::Redirect { turns: 0, percent: 50 };
        assert!(Prepared::new(&[invalid], &[unit], 100).is_err());
    }
}
