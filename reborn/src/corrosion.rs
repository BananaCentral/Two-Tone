//! Source-attributed Corrosion. The cap is shared across all sources per target.
use super::{rounded, Battle, Damage, DamageBasis, Event, MAX_UNITS};

const CAP: u8 = 10;
const DURATION: u8 = 2;

#[derive(Clone, Copy, Default)]
struct SourceStacks {
    count: u8,
    token: u64,
}

#[derive(Default)]
pub(super) struct CorrosionState {
    // Indexed by target, then source. Unit indices remain stable for the battle.
    stacks: [[SourceStacks; MAX_UNITS]; MAX_UNITS],
    turns: [u8; MAX_UNITS],
}

impl Battle<'_, '_> {
    fn trace_corrosion(
        &mut self,
        source: usize,
        target: usize,
        entry: SourceStacks,
        change: (u8, u8),
        transition: &'static str,
        turns: u8,
    ) {
        if entry.token == 0 {
            return;
        }
        super::emit(
            &mut self.trace,
            Event::StackStatus {
                token: entry.token,
                actor: if transition == "status.ticked" {
                    target
                } else {
                    source
                },
                source,
                target,
                mechanic: "status.corrosion",
                tag: "effect.dot",
                transition,
                before: i64::from(change.0),
                after: i64::from(change.1),
                remaining: u32::from(turns),
                value: u32::from(DURATION),
                tick_at: "turn_start",
            },
        );
    }

    pub(super) fn apply_corrosion(&mut self, source: usize, target: usize, count: u8) {
        if self.units[target].hp <= 0 || count == 0 || self.is_immune(target) {
            return;
        }
        let Some(state) = self.corrosion.as_ref() else {
            return;
        };
        let total: u8 = state.stacks[target].iter().map(|s| s.count).sum();
        let cap = self.dot_cap(source, CAP);
        let added = self
            .dot_stacks(target, count)
            .min(cap.saturating_sub(total));
        let old = state.stacks[target][source];
        let token = if old.count == 0 && added > 0 {
            self.next_trace_status_token()
        } else {
            old.token
        };
        let state = self.corrosion.as_mut().unwrap();
        if added > 0 {
            state.stacks[target][source] = SourceStacks {
                count: old.count + added,
                token,
            };
        }
        // Any positive application refreshes the entire target's Corrosion,
        // including an application that cannot add stacks at the shared cap.
        state.turns[target] = DURATION;
        for owner in 0..self.prep.units.len() {
            let entry = self.corrosion.as_ref().unwrap().stacks[target][owner];
            if entry.count == 0 {
                continue;
            }
            let before = if owner == source {
                old.count
            } else {
                entry.count
            };
            self.trace_corrosion(
                owner,
                target,
                entry,
                (before, entry.count),
                if before == 0 {
                    "status.applied"
                } else {
                    "status.refreshed"
                },
                DURATION,
            );
        }
    }

    /// Transfer half the total stacks without applying Screening a second time.
    pub(super) fn transfer_corrosion(&mut self, target: usize, next: usize) {
        if self.is_immune(next) { self.clear_corrosion(target); return; }
        let Some(state) = self.corrosion.as_ref() else { return; };
        let entries = state.stacks[target];
        let turns = state.turns[target];
        let total: u8 = entries.iter().map(|e| e.count).sum();
        if total == 0 { return; }
        // Preserve source credit. Round the total up, assigning remaining
        // half-stacks in formation order.
        let mut shares = [0u8; MAX_UNITS];
        for (source, entry) in entries.iter().enumerate() {
            shares[source] = entry.count / 2;
        }
        let mut remainder = total.div_ceil(2) - shares.iter().sum::<u8>();
        for (source, entry) in entries.iter().enumerate() {
            if remainder > 0 && entry.count % 2 == 1 {
                shares[source] += 1;
                remainder -= 1;
            }
        }
        self.clear_corrosion(target);
        for (source, share) in shares.iter().copied().enumerate() {
            if share == 0 { continue; }
            let cap = self.dot_cap(source, CAP);
            let state = self.corrosion.as_ref().unwrap();
            let existing: u8 = state.stacks[next].iter().map(|e| e.count).sum();
            let added = share.min(cap.saturating_sub(existing));
            if added == 0 { continue; }
            let old = state.stacks[next][source];
            let token = if old.count == 0 { self.next_trace_status_token() } else { old.token };
            let state = self.corrosion.as_mut().unwrap();
            let entry = SourceStacks { count: old.count + added, token };
            state.stacks[next][source] = entry;
            state.turns[next] = state.turns[next].max(turns);
            let remaining = state.turns[next];
            self.trace_corrosion(source, next, entry, (old.count, entry.count),
                if old.count == 0 { "status.applied" } else { "status.refreshed" }, remaining);
        }
    }

    pub(super) fn has_corrosion(&self, target: usize) -> bool {
        self.corrosion.as_ref().is_some_and(|s| s.turns[target] > 0)
    }

    pub(super) fn clear_corrosion(&mut self, target: usize) {
        let Some(state) = self.corrosion.as_mut() else { return; };
        let entries = std::mem::take(&mut state.stacks[target]);
        state.turns[target] = 0;
        for (source, entry) in entries.into_iter().enumerate() {
            if entry.count > 0 {
                self.trace_corrosion(source, target, entry, (entry.count, 0), "status.removed", 0);
            }
        }
    }

    pub(super) fn tick_corrosion(&mut self, target: usize) {
        let turns = self.corrosion.as_ref().unwrap().turns[target];
        if turns == 0 {
            return;
        }
        for source in 0..self.prep.units.len() {
            if self.units[target].hp <= 0 {
                break;
            }
            let entry = self.corrosion.as_ref().unwrap().stacks[target][source];
            if entry.count == 0 {
                continue;
            }
            self.trace_corrosion(
                source,
                target,
                entry,
                (entry.count, entry.count),
                "status.ticked",
                turns,
            );
            // One independent magical damage roll per source, using current stats.
            let attack = self.effective_attack(source);
            let raw = rounded(attack * i64::from(entry.count) * 20, 100);
            let chance = self.critical_chance(source);
            let critical = raw > 0 && chance > 0 && self.rng.below(400) < u64::from(chance);
            let defense = self.effective_defense(source, target);
            let damage = if critical {
                super::defended_ignoring(raw, attack, defense, Damage::Magical, 50)
            } else {
                super::defended(raw, attack, defense, Damage::Magical)
            };
            self.derived_damage_critical(
                source,
                target,
                damage,
                "status.corrosion.tick",
                DamageBasis {
                    source_amount: attack,
                    percent_quarters: u32::from(entry.count) * 80,
                    pool: raw,
                },
                critical,
            );
        }
        if self.units[target].hp <= 0 { return; }
        let state = self.corrosion.as_mut().unwrap();
        state.turns[target] -= 1;
        if state.turns[target] == 0 {
            let expired = std::mem::take(&mut state.stacks[target]);
            for (source, entry) in expired.iter().copied().enumerate() {
                if entry.count > 0 {
                    self.trace_corrosion(
                        source,
                        target,
                        entry,
                        (entry.count, 0),
                        "status.expired",
                        0,
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{reference_unit, simulate, trace_battle, Ability, Prepared};

    fn unit(attack: i32, crit: u16) -> crate::UnitSpec {
        let mut u = reference_unit();
        u.hp = 1000;
        u.attack = attack;
        u.magical_defense = 0;
        u.crit_quarters = crit;
        u.basic = Ability::Corrosion(1);
        u.skill = Ability::Corrosion(2);
        u.ultimate = Ability::Corrosion(3);
        u
    }

    #[test]
    fn cosmic_veil_transfers_corrosion_without_doubling() {
        let allies = [crate::Character::Aurora.spec().unwrap(), crate::Character::Zero.spec().unwrap()];
        let enemies = [unit(20, 0), unit(20, 0)];
        let prep = Prepared::new(&allies, &enemies, 100).unwrap()
            .with_characters(&[crate::Character::Aurora, crate::Character::Zero,
                crate::Character::Generic, crate::Character::Generic]).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(1, 2, 5);
        b.units[2].hp = 0;
        b.extended_death(2);
        let state = b.corrosion.as_ref().unwrap();
        assert_eq!(state.stacks[2][1].count, 0);
        assert_eq!(state.stacks[3][1].count, 3);
        assert_eq!(state.turns[3], 2);
    }

    #[test]
    fn cap_is_shared_and_overflow_preserves_existing_sources() {
        let prep = Prepared::new(&[unit(20, 0), unit(40, 0)], &[unit(20, 0)], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(0, 2, 7);
        b.apply_corrosion(1, 2, 8);
        b.apply_corrosion(1, 2, 1);
        let stacks = &b.corrosion.as_ref().unwrap().stacks[2];
        assert_eq!((stacks[0].count, stacks[1].count), (7, 3));
        b.tick_corrosion(2);
        assert_eq!(b.units[2].hp, 948); // 28 + 24
    }

    #[test]
    fn expires_after_two_target_turns_and_refreshes_all_sources_at_cap() {
        let prep = Prepared::new(&[unit(20, 0), unit(40, 0)], &[unit(20, 0)], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(0, 2, 6);
        b.apply_corrosion(1, 2, 4);
        b.tick_corrosion(2);
        assert_eq!(b.corrosion.as_ref().unwrap().turns[2], 1);
        b.apply_corrosion(1, 2, 1);
        let state = b.corrosion.as_ref().unwrap();
        assert_eq!(state.turns[2], 2);
        assert_eq!((state.stacks[2][0].count, state.stacks[2][1].count), (6, 4));
        b.tick_corrosion(2);
        b.tick_corrosion(2);
        let state = b.corrosion.as_ref().unwrap();
        assert_eq!(state.turns[2], 0);
        assert!(state.stacks[2].iter().all(|s| s.count == 0));
        let hp = b.units[2].hp;
        b.tick_corrosion(2);
        assert_eq!(b.units[2].hp, hp);
        b.apply_corrosion(1, 2, 2);
        assert_eq!(b.corrosion.as_ref().unwrap().turns[2], 2);
        assert_eq!(b.corrosion.as_ref().unwrap().stacks[2][1].count, 2);
    }

    #[test]
    fn partial_application_refreshes_every_source() {
        let prep = Prepared::new(&[unit(20, 0), unit(40, 0)], &[unit(20, 0)], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(0, 2, 8);
        b.tick_corrosion(2);
        b.apply_corrosion(1, 2, 5);
        let state = b.corrosion.as_ref().unwrap();
        assert_eq!(state.turns[2], 2);
        assert_eq!((state.stacks[2][0].count, state.stacks[2][1].count), (8, 2));
    }

    #[test]
    fn sources_roll_crit_independently_and_use_magical_defense() {
        let mut target = unit(20, 0);
        target.magical_defense = 10;
        let prep = Prepared::new(&[unit(20, 400), unit(40, 0)], &[target], 100).unwrap();
        let mut b = Battle::new(&prep, 0, None);
        b.apply_corrosion(0, 2, 5);
        b.apply_corrosion(1, 2, 5);
        b.tick_corrosion(2);
        // Source 0: 20 raw, half defense ignored, 15 * 1.5 => 23 after rounding.
        // Source 1: 40 raw, 25% magical defense => 30.
        assert_eq!(b.units[2].hp, 947);
    }

    #[test]
    fn corrosion_runs_without_named_kits_and_traces_match() {
        let prep = Prepared::new(&[unit(20, 400), unit(40, 0)], &[unit(20, 0)], 100).unwrap();
        let (_, rows) = crate::detailed_trace(&prep, 0, "corrosion-test");
        assert!(
            crate::validate_trace(&rows).is_ok(),
            "{:?}",
            crate::validate_trace(&rows)
        );
        let ticks: Vec<_> = rows
            .iter()
            .filter(|e| e.mechanic_id == "status.corrosion.tick" && e.event_type == "health.damage")
            .collect();
        assert!(!ticks.is_empty());
        assert!(ticks.iter().all(|e| e.damage_type == Some("magical")));
        assert!(ticks
            .iter()
            .any(|e| e.credit_source_id == Some(0) && e.tags.contains(&"effect.critical")));
        assert!(ticks
            .iter()
            .any(|e| e.credit_source_id == Some(1) && !e.tags.contains(&"effect.critical")));
        for seed in 0..20 {
            assert_eq!(simulate(&prep, seed), trace_battle(&prep, seed).0);
        }
    }
}
