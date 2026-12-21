//! Phase 1 rune equipment and combat triggers.
use super::{emit, rounded, Battle, Event, HitSet, Prepared, MAX_UNITS};

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
#[repr(usize)]
pub enum RuneSet {
    Amplify,
    Recycle,
    Aftermath,
    Unity,
    DarkMatter,
    EternalSun,
    Thorns,
    Sharpness,
    ArmoredAssault,
}

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
#[repr(usize)]
pub enum RuneStat {
    Hp,
    Attack,
    PhysicalDefense,
    MagicalDefense,
    Speed,
    CriticalChance,
}

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub struct Rune {
    pub set: RuneSet,
    pub stats: [RuneStat; 3],
}

#[derive(Clone, Copy, Debug, Default, Hash, PartialEq, Eq)]
pub(super) struct Loadout {
    strength: [u8; 9],
}

impl Loadout {
    fn get(self, set: RuneSet) -> u8 {
        self.strength[set as usize]
    }
    fn value(self, set: RuneSet, full: u32) -> u32 {
        (full * u32::from(self.get(set)) + 50) / 100
    }
}

impl Prepared {
    /// Equip up to four runes per unit. Each rune must have three distinct stats.
    pub fn with_runes(mut self, equipment: &[Vec<Rune>]) -> Result<Self, &'static str> {
        if self.has_runes || equipment.len() != self.units.len() {
            return Err("rune equipment must be supplied once for every unit");
        }
        for (i, runes) in equipment.iter().enumerate() {
            if runes.len() > 4 {
                return Err("a unit can equip at most four runes");
            }
            let mut counts = [0u8; 9];
            for rune in runes {
                if rune.stats[0] == rune.stats[1]
                    || rune.stats[0] == rune.stats[2]
                    || rune.stats[1] == rune.stats[2]
                {
                    return Err("rune stats must be distinct");
                }
                counts[rune.set as usize] += 1;
                let unit = &mut self.units[i];
                for stat in rune.stats {
                    match stat {
                        RuneStat::Hp => {
                            unit.hp = unit.hp.checked_add(25).ok_or("rune HP overflow")?
                        }
                        RuneStat::Attack => {
                            unit.attack =
                                unit.attack.checked_add(5).ok_or("rune attack overflow")?
                        }
                        RuneStat::PhysicalDefense => {
                            unit.physical_defense = unit
                                .physical_defense
                                .checked_add(1)
                                .ok_or("rune defense overflow")?
                        }
                        RuneStat::MagicalDefense => {
                            unit.magical_defense = unit
                                .magical_defense
                                .checked_add(1)
                                .ok_or("rune defense overflow")?
                        }
                        RuneStat::Speed => {
                            unit.speed = unit.speed.checked_add(5).ok_or("rune speed overflow")?
                        }
                        RuneStat::CriticalChance => {
                            unit.crit_quarters = unit.crit_quarters.saturating_add(10).min(400)
                        }
                    }
                }
            }
            for (slot, count) in self.runes[i].strength.iter_mut().zip(counts) {
                *slot = match count {
                    4 => 100,
                    2 | 3 => 50,
                    _ => 0,
                };
            }
        }
        // Revalidate stat limits after adding equipment.
        if self.units.iter().any(|u| {
            u.hp > 1_000_000
                || u.attack > 1_000_000
                || u.physical_defense > 1_000_000
                || u.magical_defense > 1_000_000
        }) {
            return Err("equipped stats exceed supported limits");
        }
        let sum: u32 = self.units[..self.split]
            .iter()
            .map(|u| u32::from(u.speed))
            .sum();
        self.cycle_value = (sum + self.split as u32 / 2) / self.split as u32;
        self.has_runes = self.runes.iter().any(|r| r.strength.iter().any(|&v| v > 0));
        Ok(self)
    }
}

#[derive(Clone, Copy, Default)]
struct Wearer {
    ready_at: [u32; 9],
    amplify: u8,
    dark_immunity_turn: Option<u32>,
}

pub(super) struct RuneState {
    wearers: [Wearer; MAX_UNITS],
    skill: Option<usize>,
    skill_count: u8,
}
impl Default for RuneState {
    fn default() -> Self {
        Self {
            wearers: [Wearer::default(); MAX_UNITS],
            skill: None,
            skill_count: 0,
        }
    }
}

impl Battle<'_, '_> {
    fn rune_ready(&self, actor: usize, set: RuneSet) -> bool {
        self.prep.runes[actor].get(set) > 0
            && self
                .rune_state
                .as_ref()
                .is_some_and(|s| self.units[actor].turns >= s.wearers[actor].ready_at[set as usize])
    }
    fn rune_cooldown(&mut self, actor: usize, set: RuneSet, turns: u32) {
        if let Some(state) = self.rune_state.as_mut() {
            state.wearers[actor].ready_at[set as usize] =
                self.units[actor].turns.saturating_add(turns + 1);
            self.effect(actor, actor, "rune.cooldown", i64::from(turns));
        }
    }
    pub(super) fn energy_cost(&self, actor: usize) -> u32 {
        let reduction = self.prep.runes[actor].value(RuneSet::EternalSun, 10);
        u32::from(self.prep.units[actor].ultimate_cost)
            .saturating_sub(reduction)
            .max(1)
    }
    pub(super) fn rune_attack_value(&self, actor: usize, attack: i64) -> i64 {
        let load = self.prep.runes[actor];
        let halves = match load.get(RuneSet::ArmoredAssault) {
            100 => 4,
            50 => 3,
            _ => return attack,
        };
        let unit = self.shredded_defenses(actor);
        // The equipped Attack stat contributes five budget points per stat point.
        let numerator =
            (i64::from(unit.physical_defense) + i64::from(unit.magical_defense)) * halves * 5
                + attack * 2;
        if numerator < 0 {
            -rounded(-numerator, 10)
        } else {
            rounded(numerator, 10)
        }
    }
    pub(super) fn rune_crit_chance(&self, actor: usize, chance: u16) -> u16 {
        let bonus = self.prep.runes[actor].value(RuneSet::Sharpness, 50);
        ((u32::from(chance) * (100 + bonus) + 50) / 100).min(400) as u16
    }
    pub(super) fn rune_critical_damage(&self, actor: usize, damage: i64) -> i64 {
        let bonus = self.prep.runes[actor].value(RuneSet::Sharpness, 50);
        rounded(damage * 3 * i64::from(100 + bonus), 200)
    }
    pub(super) fn rune_skill_begin(&mut self, actor: usize) {
        if self.rune_state.is_none() {
            return;
        }
        let state = self.rune_state.as_mut().unwrap();
        if state.skill == Some(actor) {
            state.skill_count = state.skill_count.saturating_add(1);
        } else {
            state.skill = Some(actor);
            state.skill_count = 1;
        }
        if self.rune_ready(actor, RuneSet::Recycle) {
            let side = self.prep.side(actor);
            let old = self.sp[side];
            self.sp[side] =
                (old + self.prep.runes[actor].value(RuneSet::Recycle, 2)).min(self.sp_cap[side]);
            if self.sp[side] > old {
                self.effect(actor, actor, "rune.recycle", i64::from(self.sp[side] - old));
                self.rune_cooldown(actor, RuneSet::Recycle, 2);
            }
        }
    }
    pub(super) fn rune_skill_end(&mut self, actor: usize) {
        if !self
            .rune_state
            .as_ref()
            .is_some_and(|s| s.skill == Some(actor))
        {
            return;
        }
        let state = self.rune_state.as_mut().unwrap();
        state.skill = None;
        let count = state.skill_count;
        state.skill_count = 0;
        if self.rune_ready(actor, RuneSet::Amplify) {
            let w = &mut self.rune_state.as_mut().unwrap().wearers[actor];
            w.amplify = w.amplify.saturating_add(count).min(3);
            self.effect(actor, actor, "rune.amplify", i64::from(count));
        }
        if self.rune_ready(actor, RuneSet::EternalSun) {
            let energy = self.prep.runes[actor].value(RuneSet::EternalSun, 10);
            self.energy(actor, energy);
            self.effect(actor, actor, "rune.eternal_sun", i64::from(energy));
            self.rune_cooldown(actor, RuneSet::EternalSun, 1);
        }
    }
    pub(super) fn rune_basic_amp(&self, actor: usize) -> u32 {
        self.rune_state.as_ref().map_or(0, |s| {
            u32::from(s.wearers[actor].amplify) * self.prep.runes[actor].value(RuneSet::Amplify, 20)
        })
    }
    pub(super) fn rune_basic_end(&mut self, actor: usize, hits: HitSet) {
        if self.rune_state.is_none() {
            return;
        }
        if hits.landed && self.rune_state.as_ref().unwrap().wearers[actor].amplify > 0 {
            self.rune_state.as_mut().unwrap().wearers[actor].amplify = 0;
            self.rune_cooldown(actor, RuneSet::Amplify, 1);
        }
        if self.units[actor].hp > 0 && self.rune_ready(actor, RuneSet::Thorns) {
            let amount = rounded(
                i64::from(self.prep.units[actor].hp)
                    * i64::from(self.prep.runes[actor].value(RuneSet::Thorns, 10)),
                100,
            );
            self.units[actor].shield += amount;
            emit(
                &mut self.trace,
                Event::Shield {
                    target: actor,
                    amount,
                },
            );
            self.effect(actor, actor, "rune.thorns.shield", amount);
            self.rune_cooldown(actor, RuneSet::Thorns, 2);
        }
    }
    pub(super) fn rune_reflect(&mut self, attacker: usize, target: usize, absorbed: i64) {
        if self.rune_state.is_none() || attacker == target || absorbed == 0 {
            return;
        }
        let percent = self.prep.runes[target].value(RuneSet::Thorns, 25);
        if percent > 0 && self.units[attacker].hp > 0 {
            let amount = rounded(absorbed * i64::from(percent), 100);
            if amount > 0 {
                self.derived_damage(target, attacker, amount, "rune.thorns");
            }
        }
    }
    pub(super) fn rune_echo(&mut self, actor: usize, hits: HitSet) {
        if !self
            .rune_state
            .as_ref()
            .is_some_and(|s| s.skill == Some(actor))
            || !self.rune_ready(actor, RuneSet::Aftermath)
        {
            return;
        }
        let percent = self.prep.runes[actor].value(RuneSet::Aftermath, 50);
        let pool = rounded(
            hits.lost[..hits.len].iter().sum::<i64>() * i64::from(percent),
            100,
        );
        let side = 1 - self.prep.side(actor);
        let mut targets = [0; super::MAX_TEAM];
        let mut n = 0;
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 {
                targets[n] = i;
                n += 1;
            }
        }
        if pool == 0 || n == 0 {
            return;
        }
        for (pos, &target) in targets[..n].iter().enumerate() {
            let share = pool / n as i64 + i64::from((pos as i64) < pool % n as i64);
            self.derived_damage(actor, target, share, "rune.aftermath");
        }
        self.effect(actor, actor, "rune.aftermath", pool);
        self.rune_cooldown(actor, RuneSet::Aftermath, 1);
    }
    pub(super) fn rune_unity(&mut self, actor: usize) {
        if !self
            .rune_state
            .as_ref()
            .is_some_and(|s| s.skill == Some(actor))
            || !self.rune_ready(actor, RuneSet::Unity)
        {
            return;
        }
        let percent = self.prep.runes[actor].value(RuneSet::Unity, 25);
        let side = self.prep.side(actor);
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 && self.adjust_progress(i, (percent * 4) as i32).is_none() {
                self.timing_error = true;
            }
        }
        self.effect(actor, actor, "rune.unity", i64::from(percent));
        self.rune_cooldown(actor, RuneSet::Unity, 2);
    }
    pub(super) fn rune_ultimate(&mut self, actor: usize) {
        if !self.rune_ready(actor, RuneSet::DarkMatter) {
            return;
        }
        let percent = self.prep.runes[actor].value(RuneSet::DarkMatter, 100);
        for i in self.prep.range(1 - self.prep.side(actor)) {
            if self.units[i].hp <= 0
                || self.rune_state.as_ref().unwrap().wearers[i]
                    .dark_immunity_turn
                    .is_some()
            {
                continue;
            }
            if self.adjust_progress(i, -(percent as i32 * 4)).is_none() {
                self.timing_error = true;
            }
            self.rune_state.as_mut().unwrap().wearers[i].dark_immunity_turn =
                Some(self.units[i].turns);
            self.effect(actor, i, "rune.dark_matter", i64::from(percent));
        }
    }
    pub(super) fn rune_finish(&mut self, actor: usize) {
        if let Some(state) = self.rune_state.as_mut() {
            let w = &mut state.wearers[actor];
            if w.dark_immunity_turn
                .is_some_and(|t| t < self.units[actor].turns)
            {
                w.dark_immunity_turn = None;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{simulate, simulate_parallel, trace_battle, Character, Enemy, Outcome};

    fn equipment(set: RuneSet, count: usize) -> Vec<Rune> {
        vec![
            Rune {
                set,
                stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed]
            };
            count
        ]
    }
    fn prepared(set: RuneSet, count: usize) -> Prepared {
        let soul = Character::Soul.spec().unwrap();
        Prepared::against_enemies(&[soul], &[Enemy::Bear], 500)
            .unwrap()
            .with_runes(&[equipment(set, count), vec![]])
            .unwrap()
    }
    #[test]
    fn equipment_validates_and_scales() {
        let soul = Character::Soul.spec().unwrap();
        let prep = Prepared::new(&[soul], &[soul], 500).unwrap();
        let mut bad = equipment(RuneSet::Amplify, 1);
        bad[0].stats[1] = RuneStat::Hp;
        assert!(prep.clone().with_runes(&[bad, vec![]]).is_err());
        assert!(prep
            .clone()
            .with_runes(&[equipment(RuneSet::Amplify, 5), vec![]])
            .is_err());
        let p = prep
            .with_runes(&[equipment(RuneSet::Amplify, 3), vec![]])
            .unwrap();
        assert_eq!(p.units[0].hp, 175);
        assert_eq!(p.units[0].attack, 35);
        assert_eq!(p.units[0].speed, 35);
        assert_eq!(p.runes[0].get(RuneSet::Amplify), 50);
        assert!(p.clone().with_runes(&[vec![], vec![]]).is_err());
        assert_eq!(p.runes[0].value(RuneSet::Unity, 25), 0);
    }
    #[test]
    fn static_sets_and_energy_cost() {
        let p = prepared(RuneSet::Sharpness, 4);
        let b = Battle::new(&p, 0, None);
        assert_eq!(b.critical_chance(0), 60);
        assert_eq!(b.rune_critical_damage(0, 100), 225);
        let p = prepared(RuneSet::Sharpness, 2);
        let b = Battle::new(&p, 0, None);
        assert_eq!(b.rune_critical_damage(0, 100), 188);
        let p = prepared(RuneSet::EternalSun, 4);
        let b = Battle::new(&p, 0, None);
        assert_eq!(b.energy_cost(0), 90);
        assert_eq!(b.units[0].energy, 40);
        let p = prepared(RuneSet::ArmoredAssault, 4);
        let b = Battle::new(&p, 0, None);
        assert_eq!(b.rune_attack_value(0, 20), 20);
    }
    #[test]
    fn triggers_and_cooldowns() {
        let p = prepared(RuneSet::Amplify, 4);
        let mut b = Battle::new(&p, 1, None);
        b.rune_skill_begin(0);
        b.rune_skill_begin(0);
        b.rune_skill_end(0);
        assert_eq!(b.rune_basic_amp(0), 40);
        b.rune_basic_end(
            0,
            HitSet {
                landed: true,
                ..HitSet::default()
            },
        );
        assert_eq!(b.rune_basic_amp(0), 0);
        assert!(!b.rune_ready(0, RuneSet::Amplify));
        b.units[0].turns = 2;
        assert!(b.rune_ready(0, RuneSet::Amplify));

        let p = prepared(RuneSet::Thorns, 4);
        let mut b = Battle::new(&p, 0, None);
        b.rune_basic_end(0, HitSet::default());
        assert_eq!(b.units[0].shield, 20);
        assert!(!b.rune_ready(0, RuneSet::Thorns));
        let hp = b.units[1].hp;
        b.rune_reflect(1, 0, 20);
        assert_eq!(b.units[1].hp, hp - 5);

        let p = prepared(RuneSet::Recycle, 2);
        let mut b = Battle::new(&p, 0, None);
        b.sp[0] = 2;
        b.rune_skill_begin(0);
        assert_eq!(b.sp[0], 3);
        assert!(!b.rune_ready(0, RuneSet::Recycle));
    }
    #[test]
    fn active_sets_are_deterministic_across_workers_and_traces() {
        for set in [
            RuneSet::Amplify,
            RuneSet::Recycle,
            RuneSet::Aftermath,
            RuneSet::Unity,
            RuneSet::DarkMatter,
            RuneSet::EternalSun,
            RuneSet::Thorns,
            RuneSet::Sharpness,
            RuneSet::ArmoredAssault,
        ] {
            let p = prepared(set, 4);
            let seeds: Vec<_> = (0..100).collect();
            let serial = simulate_parallel(&p, &seeds, 1);
            assert_eq!(serial, simulate_parallel(&p, &seeds, 4));
            for seed in 0..10 {
                let result = simulate(&p, seed);
                assert_ne!(result.outcome, Outcome::TimingError);
                assert_eq!(result, trace_battle(&p, seed).0);
            }
        }
    }

    #[test]
    fn echo_unity_dark_matter_and_sun_resolve() {
        let p = prepared(RuneSet::Aftermath, 4);
        let mut b = Battle::new(&p, 0, None);
        let mut hits = HitSet::default();
        hits.push(1, 20, false);
        let hp = b.units[1].hp;
        b.rune_skill_begin(0);
        b.rune_echo(0, hits);
        assert_eq!(b.units[1].hp, hp - 10);
        assert!(!b.rune_ready(0, RuneSet::Aftermath));

        let p = prepared(RuneSet::Unity, 2);
        let mut b = Battle::new(&p, 0, None);
        b.rune_unity(0);
        assert!(b.rune_ready(0, RuneSet::Unity));
        b.rune_skill_begin(0);
        b.rune_unity(0);
        assert!(!b.rune_ready(0, RuneSet::Unity));

        let p = prepared(RuneSet::DarkMatter, 4);
        let mut b = Battle::new(&p, 0, None);
        b.rune_ultimate(0);
        assert!(b.rune_state.as_ref().unwrap().wearers[1]
            .dark_immunity_turn
            .is_some());
        b.units[1].turns += 1;
        b.rune_finish(1);
        assert!(b.rune_state.as_ref().unwrap().wearers[1]
            .dark_immunity_turn
            .is_none());

        let p = prepared(RuneSet::EternalSun, 4);
        let mut b = Battle::new(&p, 0, None);
        b.rune_skill_begin(0);
        b.rune_skill_end(0);
        assert_eq!(b.units[0].energy, 50);
        assert!(!b.rune_ready(0, RuneSet::EternalSun));
    }
}
