//! Phase 1 rune equipment and combat triggers.
use super::{rounded, Battle, HitSet, Prepared, MAX_UNITS};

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
    GuidingLight,
    Adaptability,
}

const COOLDOWN_NAMES: [&str; 10] = [
    "rune.amplify.cooldown",
    "rune.recycle.cooldown",
    "rune.aftermath.cooldown",
    "rune.unity.cooldown",
    "rune.dark_matter.cooldown",
    "rune.eternal_sun.cooldown",
    "rune.thorns.cooldown",
    "rune.sharpness.cooldown",
    "rune.guiding_light.cooldown",
    "rune.adaptability.cooldown",
];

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
    /// Main stat first, followed by three distinct substats.
    pub stats: [RuneStat; 4],
}

impl RuneStat {
    /// Shared baseline for 100 character budget points. Critical Chance uses quarters of a percent.
    pub const fn baseline(self) -> u16 {
        match self {
            Self::Hp => 80,
            Self::Attack | Self::Speed => 20,
            Self::PhysicalDefense | Self::MagicalDefense => 5,
            Self::CriticalChance => 40,
        }
    }

    pub const fn from_budget(self, points: u16) -> u16 {
        ((self.baseline() as u32 * points as u32 + 50) / 100) as u16
    }

    pub const fn rune_bonus(self, main: bool) -> u16 {
        self.from_budget(if main { 40 } else { 20 })
    }
}

#[derive(Clone, Copy, Debug, Default, Hash, PartialEq, Eq)]
pub(super) struct Loadout {
    strength: [u8; 10],
}

impl Loadout {
    fn get(self, set: RuneSet) -> u8 {
        self.strength[set as usize]
    }
    pub(super) fn value(self, set: RuneSet, full: u32) -> u32 {
        (full * u32::from(self.get(set)) + 50) / 100
    }
}

impl Prepared {
    /// Equip up to four runes per unit. Each rune has a main stat and three distinct substats.
    pub fn with_runes(mut self, equipment: &[Vec<Rune>]) -> Result<Self, &'static str> {
        if self.has_runes || equipment.len() != self.units.len() {
            return Err("rune equipment must be supplied once for every unit");
        }
        // Apply Hunter's permanent HP multiplier to the final equipped HP.
        for i in 0..self.units.len() {
            self.units[i].hp -= self.hunter_hp_bonus[i];
            self.hunter_hp_bonus[i] = 0;
        }
        for (i, runes) in equipment.iter().enumerate() {
            if runes.len() > 4 {
                return Err("a unit can equip at most four runes");
            }
            let mut counts = [0u8; 10];
            let mut main_stats = 0u8;
            for rune in runes {
                let main_bit = 1u8 << rune.stats[0] as usize;
                if main_stats & main_bit != 0 {
                    return Err("equipped runes must have distinct main stats");
                }
                main_stats |= main_bit;
                if rune.stats.iter().enumerate().any(|(i, stat)| rune.stats[..i].contains(stat)) {
                    return Err("rune stats must be distinct");
                }
                counts[rune.set as usize] += 1;
                let unit = &mut self.units[i];
                for (slot, stat) in rune.stats.into_iter().enumerate() {
                    let bonus = stat.rune_bonus(slot == 0);
                    match stat {
                        RuneStat::Hp => {
                            unit.hp = unit.hp.checked_add(i32::from(bonus)).ok_or("rune HP overflow")?
                        }
                        RuneStat::Attack => {
                            unit.attack =
                                unit.attack.checked_add(i32::from(bonus)).ok_or("rune attack overflow")?
                        }
                        RuneStat::PhysicalDefense => {
                            unit.physical_defense = unit
                                .physical_defense
                                .checked_add(i32::from(bonus))
                                .ok_or("rune defense overflow")?
                        }
                        RuneStat::MagicalDefense => {
                            unit.magical_defense = unit
                                .magical_defense
                                .checked_add(i32::from(bonus))
                                .ok_or("rune defense overflow")?
                        }
                        RuneStat::Speed => {
                            unit.speed = unit.speed.checked_add(i32::from(bonus)).ok_or("rune speed overflow")?
                        }
                        RuneStat::CriticalChance => {
                            unit.crit_quarters = unit.crit_quarters.saturating_add(bonus).min(400)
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
        for i in 0..self.units.len() {
            if self.characters[i] == super::Character::Hunter {
                let bonus = rounded(i64::from(self.units[i].hp) * 25, 100) as i32;
                self.units[i].hp = self.units[i].hp.checked_add(bonus).ok_or("Hunter HP overflow")?;
                self.hunter_hp_bonus[i] = bonus;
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
        self.has_runes = self.runes.iter().any(|r| r.strength.iter().any(|&v| v > 0));
        Ok(self)
    }
}

#[derive(Clone, Copy, Default)]
struct Wearer {
    ready_at: [u32; 10],
    amplify: u8,
    adaptability: bool,
    adaptability_active: bool,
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
    pub(super) fn rune_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        if let Some(state) = &self.rune_state {
            let wearer = &state.wearers[i];
            if wearer.adaptability {
                out.insert((i, "rune.adaptability"), (1, 0));
            }
            if wearer.amplify > 0 {
                out.insert((i, "rune.amplify"), (i64::from(wearer.amplify), 0));
            }
            if let Some(immunity_turn) = wearer.dark_immunity_turn {
                let elapsed = self.units[i].turns.saturating_sub(immunity_turn);
                let remaining = 2u32.saturating_sub(elapsed);
                out.insert((i, "rune.dark_matter.immunity"), (i64::from(remaining), remaining));
            }
            for (name, ready) in COOLDOWN_NAMES.into_iter().zip(wearer.ready_at) {
                if ready > self.units[i].turns + 1 {
                    let remaining = ready - self.units[i].turns - 1;
                    out.insert((i, name), (i64::from(remaining), remaining));
                }
            }
        }
    }

    fn rune_ready(&self, actor: usize, set: RuneSet) -> bool {
        self.prep.runes[actor].get(set) > 0
            && self
                .rune_state
                .as_ref()
                .is_some_and(|s| self.units[actor].turns >= s.wearers[actor].ready_at[set as usize])
    }
    fn rune_cooldown(&mut self, actor: usize, set: RuneSet, turns: u32) {
        if self.rune_state.is_some() {
            self.status_grant(actor, actor, COOLDOWN_NAMES[set as usize], |b| {
                b.rune_state.as_mut().unwrap().wearers[actor].ready_at[set as usize] =
                    b.units[actor].turns.saturating_add(turns + 1);
            });
            self.effect(actor, actor, "rune.cooldown", i64::from(turns));
        }
    }
    pub(super) fn energy_cost(&self, actor: usize) -> u32 {
        u32::from(self.prep.units[actor].ultimate_cost)
    }
    pub(super) fn rune_crit_chance(&self, actor: usize, chance: u16) -> u16 {
        let bonus = self.prep.runes[actor].value(RuneSet::Sharpness, 50);
        ((u32::from(chance) * (100 + bonus) + 50) / 100).min(400) as u16
    }
    pub(super) fn critical_damage_bonus(&self, actor: usize) -> u32 {
        self.prep.runes[actor].value(RuneSet::Sharpness, 50)
            + if self.prep.characters[actor] == super::Character::Dylan { 50 } else { 0 }
            + if self.character_state[actor].extra.hunter_crit > 0 { 50 } else { 0 }
    }
    pub(super) fn rune_critical_damage(&self, actor: usize, damage: i64) -> i64 {
        rounded(damage * 3 * i64::from(100 + self.critical_damage_bonus(actor)), 200)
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
        if self
            .rune_state
            .as_ref()
            .is_none_or(|s| s.skill != Some(actor))
        {
            return;
        }
        let state = self.rune_state.as_mut().unwrap();
        state.skill = None;
        let count = state.skill_count;
        state.skill_count = 0;
        state.wearers[actor].adaptability_active = false;
        if self.rune_ready(actor, RuneSet::Amplify) {
            self.status_grant(actor, actor, "rune.amplify", |b| {
                let w = &mut b.rune_state.as_mut().unwrap().wearers[actor];
                w.amplify = w.amplify.saturating_add(count).min(3);
            });
            self.effect(actor, actor, "rune.amplify", i64::from(count));
        }
        if self.units[actor].hp > 0 && self.rune_ready(actor, RuneSet::GuidingLight) {
            // Speed effects use quarter-percent points. Half strength is 12.5%.
            let bonus = self.prep.runes[actor].value(RuneSet::GuidingLight, 100);
            if self.speed_effect(actor, actor, bonus as i32, 2).is_none() {
                self.timing_error = true;
            }
            self.effect(actor, actor, "rune.guiding_light", i64::from(bonus));
            self.rune_cooldown(actor, RuneSet::GuidingLight, 2);
        }
        if self.rune_ready(actor, RuneSet::EternalSun) {
            let energy = self.prep.runes[actor].value(RuneSet::EternalSun, 20);
            self.energy(actor, energy);
            self.effect(actor, actor, "rune.eternal_sun", i64::from(energy));
            self.rune_cooldown(actor, RuneSet::EternalSun, 1);
        }
    }
    /// Apply the bonus to every hit of the next damaging Skill only.
    pub(super) fn rune_skill_amp(&mut self, actor: usize) -> u32 {
        let Some(state) = self.rune_state.as_ref() else { return 0 };
        if state.skill != Some(actor) { return 0; }
        let wearer = state.wearers[actor];
        if !wearer.adaptability && !wearer.adaptability_active { return 0; }
        if wearer.adaptability {
            self.status_edit(actor, actor, "status.removed", None, |b| {
                let w = &mut b.rune_state.as_mut().unwrap().wearers[actor];
                w.adaptability = false;
                w.adaptability_active = true;
            });
            self.effect(actor, actor, "rune.adaptability", i64::from(self.prep.runes[actor].value(RuneSet::Adaptability, 50)));
            self.rune_cooldown(actor, RuneSet::Adaptability, 1);
        }
        self.prep.runes[actor].value(RuneSet::Adaptability, 50)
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
        if self.rune_ready(actor, RuneSet::Adaptability)
            && !self.rune_state.as_ref().unwrap().wearers[actor].adaptability
        {
            self.status_grant(actor, actor, "rune.adaptability", |b| {
                b.rune_state.as_mut().unwrap().wearers[actor].adaptability = true;
            });
            self.effect(actor, actor, "rune.adaptability", i64::from(self.prep.runes[actor].value(RuneSet::Adaptability, 50)));
        }
        if hits.landed && self.rune_state.as_ref().unwrap().wearers[actor].amplify > 0 {
            self.status_edit(actor, actor, "status.removed", None, |b| {
                b.rune_state.as_mut().unwrap().wearers[actor].amplify = 0
            });
            self.rune_cooldown(actor, RuneSet::Amplify, 1);
        }
        if self.units[actor].hp > 0 && self.rune_ready(actor, RuneSet::Thorns) {
            let amount = rounded(
                i64::from(self.prep.units[actor].hp)
                    * i64::from(self.prep.runes[actor].value(RuneSet::Thorns, 10)),
                100,
            );
            self.gain_shield(actor, actor, amount);
            self.effect(actor, actor, "rune.thorns.shield", amount);
            self.rune_cooldown(actor, RuneSet::Thorns, 2);
        }
    }
    pub(super) fn rune_reflect(&mut self, attacker: usize, target: usize, absorbed: i64) {
        if self.rune_state.is_none() || attacker == target || absorbed == 0 {
            return;
        }
        let strength = self.prep.runes[target].get(RuneSet::Thorns);
        if strength > 0 && self.units[attacker].hp > 0 {
            let amount = rounded(absorbed * 25 * i64::from(strength), 10_000);
            if amount > 0 {
                self.derived_damage(
                    target,
                    attacker,
                    amount,
                    "rune.thorns",
                    super::DamageBasis {
                        source_amount: absorbed,
                        percent_quarters: u32::from(strength),
                        pool: amount,
                    },
                );
            }
        }
    }
    pub(super) fn rune_echo(&mut self, actor: usize, hits: HitSet) {
        if self
            .rune_state
            .as_ref()
            .is_none_or(|s| s.skill != Some(actor))
            || !self.rune_ready(actor, RuneSet::Aftermath)
        {
            return;
        }
        let percent = self.prep.runes[actor].value(RuneSet::Aftermath, 50);
        let source_amount = hits.lost[..hits.len].iter().sum::<i64>();
        let pool = rounded(source_amount * i64::from(percent), 100);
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
            self.derived_damage(
                actor,
                target,
                share,
                "rune.aftermath",
                super::DamageBasis {
                    source_amount,
                    percent_quarters: percent * 4,
                    pool,
                },
            );
        }
        self.effect(actor, actor, "rune.aftermath", pool);
        self.rune_cooldown(actor, RuneSet::Aftermath, 1);
    }
    pub(super) fn rune_unity(&mut self, actor: usize) {
        if self
            .rune_state
            .as_ref()
            .is_none_or(|s| s.skill != Some(actor))
            || !self.rune_ready(actor, RuneSet::Unity)
        {
            return;
        }
        let quarters = u32::from(self.prep.runes[actor].get(RuneSet::Unity));
        let side = self.prep.side(actor);
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 && self.adjust_progress(i, quarters as i32).is_none() {
                self.timing_error = true;
            }
        }
        self.effect(
            actor,
            actor,
            "rune.unity.advance_quarters",
            i64::from(quarters),
        );
        self.rune_cooldown(actor, RuneSet::Unity, 2);
    }
    pub(super) fn rune_ultimate(&mut self, actor: usize) {
        if !self.rune_ready(actor, RuneSet::DarkMatter) {
            return;
        }
        let enemies = self.prep.range(1 - self.prep.side(actor));
        let living = enemies.clone().filter(|&i| self.units[i].hp > 0).count();
        if living == 0 {
            return;
        }
        // Count all living enemies, including those immune to this activation.
        let full = 100u32.saturating_sub(10 * (living as u32 - 1));
        let percent = self.prep.runes[actor].value(RuneSet::DarkMatter, full);
        for i in enemies {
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
            self.status_grant(actor, i, "rune.dark_matter.immunity", |b| {
                b.rune_state.as_mut().unwrap().wearers[i].dark_immunity_turn =
                    Some(b.units[i].turns);
            });
            self.effect(actor, i, "rune.dark_matter", i64::from(percent));
        }
    }
    pub(super) fn rune_finish(&mut self, actor: usize) {
        if self.rune_state.as_ref().is_some_and(|state| {
            state.wearers[actor]
                .dark_immunity_turn
                .is_some_and(|t| self.units[actor].turns.saturating_sub(t) >= 2)
        }) {
            self.status_edit(actor, actor, "status.expired", None, |b| {
                b.rune_state.as_mut().unwrap().wearers[actor].dark_immunity_turn = None
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{simulate, simulate_parallel, trace_battle, Character, Enemy, Outcome};

    fn equipment(set: RuneSet, count: usize) -> Vec<Rune> {
        (0..count).map(|i| {
            let mut rune = Rune {
                set,
                stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
            };
            rune.stats.swap(0, i % 4);
            rune
        }).collect()
    }
    fn prepared(set: RuneSet, count: usize) -> Prepared {
        let soul = Character::Soul.spec().unwrap();
        Prepared::against_enemies(&[soul], &[Enemy::Bear], 500)
            .unwrap()
            .with_runes(&[equipment(set, count), vec![]])
            .unwrap()
    }
    #[test]
    fn budget_and_rune_values_follow_shared_baselines() {
        let stats = [RuneStat::Hp, RuneStat::Attack, RuneStat::PhysicalDefense,
            RuneStat::MagicalDefense, RuneStat::Speed, RuneStat::CriticalChance];
        assert_eq!(stats.map(|s| s.from_budget(100)), [80, 20, 5, 5, 20, 40]);
        assert_eq!(stats.map(|s| s.rune_bonus(true)), [32, 8, 2, 2, 8, 16]);
        assert_eq!(stats.map(|s| s.rune_bonus(false)), [16, 4, 1, 1, 4, 8]);
        for character in [Character::Soul, Character::Dawn, Character::Dylan,
            Character::Luna, Character::Logan, Character::Lily, Character::Tsunade,
            Character::Angel, Character::Aurora, Character::Shade] {
            assert_eq!(character.stat_budget().unwrap().iter().sum::<u16>(), 600);
        }
    }

    #[test]
    fn main_stats_must_be_unique_per_wearer_but_substats_can_overlap() {
        let soul = Character::Soul.spec().unwrap();
        let prep = Prepared::new(&[soul, soul], &[soul], 500).unwrap();
        let rune = Rune { set: RuneSet::Unity, stats: [
            RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense
        ] };
        assert!(prep.clone().with_runes(&[vec![rune, rune], vec![], vec![]]).is_err());
        let mut other = rune;
        other.stats.swap(0, 1);
        assert!(prep.with_runes(&[vec![rune, other], vec![rune], vec![]]).is_ok());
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
        assert_eq!(p.units[0].hp, 144);
        assert_eq!(p.units[0].attack, 36);
        assert_eq!(p.units[0].speed, 36);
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
        assert_eq!(b.energy_cost(0), 100);
        assert_eq!(b.units[0].energy, 40);
    }
    #[test]
    fn adaptability_arms_on_basic_and_consumes_only_on_damaging_skill() {
        for (pieces, bonus) in [(2, 25), (4, 50)] {
            let p = prepared(RuneSet::Adaptability, pieces);
            let mut b = Battle::new(&p, 0, None);
            b.units[0].turns = 1;
            assert_eq!(b.rune_skill_amp(0), 0);
            b.rune_basic_end(0, HitSet::default());
            assert!(b.rune_ready(0, RuneSet::Adaptability));
            // A non-damaging Skill leaves the bonus available.
            b.rune_skill_begin(0);
            b.rune_skill_end(0);
            assert_eq!(b.rune_skill_amp(0), 0);
            b.units[0].turns = 2;
            assert!(b.rune_ready(0, RuneSet::Adaptability));
            b.rune_skill_begin(0);
            assert_eq!(b.rune_skill_amp(0), bonus);
            assert!(!b.rune_ready(0, RuneSet::Adaptability));
            assert_eq!(b.rune_skill_amp(0), bonus); // all hits of this Skill
            b.rune_skill_end(0);
            b.rune_skill_begin(0);
            assert_eq!(b.rune_skill_amp(0), 0);
            b.rune_skill_end(0);
            b.rune_basic_end(0, HitSet::default());
            b.rune_skill_begin(0);
            assert_eq!(b.rune_skill_amp(0), 0);
            b.rune_skill_end(0);
            b.units[0].turns = 4;
            assert!(b.rune_ready(0, RuneSet::Adaptability));
            b.rune_basic_end(0, HitSet::default());
            b.rune_skill_begin(0);
            assert_eq!(b.rune_skill_amp(0), bonus);
        }
    }
    #[test]
    fn adaptability_increases_each_skill_hit_without_boosting_basics() {
        use crate::{reference_unit, Damage, Shape, Strike};
        let unit = crate::UnitSpec { attack: 100, crit_quarters: 0, ..reference_unit() };
        let target = crate::UnitSpec { hp: 1000, ..unit };
        let prep = Prepared::new(&[unit], &[target, target], 100).unwrap()
            .with_runes(&[equipment(RuneSet::Adaptability, 4), vec![], vec![]]).unwrap();
        let strike = Strike { damage: Damage::True, shape: Shape::Aoe, quarters: 4 };
        let mut b = Battle::new(&prep, 0, None);
        b.rune_basic_end(0, HitSet::default());
        let before = b.units[1].hp;
        b.character_attack(0, strike, None, 4, 0, false);
        let basic_damage = before - b.units[1].hp;
        b.rune_skill_begin(0);
        let before = [b.units[1].hp, b.units[2].hp];
        b.character_attack(0, strike, None, 4, 0, false);
        assert_eq!(before[0] - b.units[1].hp, basic_damage * 3 / 2);
        assert_eq!(before[1] - b.units[2].hp, basic_damage * 3 / 2);
        b.rune_skill_end(0);
        b.rune_skill_begin(0);
        assert_eq!(b.rune_skill_amp(0), 0);
    }
    #[test]
    fn guiding_light_boosts_speed_and_respects_owner_turn_cooldown() {
        for (pieces, bonus) in [(2, 50), (4, 100)] {
            let p = prepared(RuneSet::GuidingLight, pieces);
            let mut b = Battle::new(&p, 0, None);
            let base = b.current_speed(0);
            b.units[0].turns = 1;
            b.rune_skill_begin(0);
            b.rune_skill_end(0);
            assert_eq!(b.speed_effects[0].percent_quarters, bonus);
            assert!(b.current_speed(0) > base);
            assert!(!b.rune_ready(0, RuneSet::GuidingLight));
            b.finish_turn(0).unwrap();
            assert_eq!(b.speed_effects[0].remaining, 2);
            for turn in 2..=3 {
                b.units[0].turns = turn;
                b.rune_skill_begin(0);
                b.rune_skill_end(0);
                assert!(!b.rune_ready(0, RuneSet::GuidingLight));
                b.finish_turn(0).unwrap();
            }
            assert!(b.speed_effects.is_empty());
            assert_eq!(b.current_speed(0), base);
            b.units[0].turns = 4;
            assert!(b.rune_ready(0, RuneSet::GuidingLight));
            b.rune_skill_begin(0);
            b.rune_skill_end(0);
            assert_eq!(b.speed_effects[0].percent_quarters, bonus);
        }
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
        assert_eq!(b.units[0].shield, 16);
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
            RuneSet::GuidingLight,
            RuneSet::Adaptability,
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
    fn dark_matter_scales_with_living_enemies() {
        for (count, full) in [(1, 100), (2, 90), (3, 80), (4, 70), (5, 60)] {
            for (pieces, percent) in [(2, full / 2), (4, full)] {
                let p = Prepared::against_enemies(&[Character::Soul.spec().unwrap()],
                    &vec![Enemy::Bear; count], 500).unwrap()
                    .with_runes(&[equipment(RuneSet::DarkMatter, pieces)]
                        .into_iter().chain((0..count).map(|_| vec![])).collect::<Vec<_>>())
                    .unwrap();
                let mut b = Battle::new(&p, 0, None);
                b.ensure_timeline().unwrap();
                let before = b.timeline.as_ref().unwrap().progress_at_now(1).unwrap();
                b.rune_ultimate(0);
                let after = b.timeline.as_ref().unwrap().progress_at_now(1).unwrap();
                assert_eq!((before.n * after.d - after.n * before.d) * 100,
                    i128::from(percent) * before.d * after.d);
                for i in 1..=count {
                    assert!(b.rune_state.as_ref().unwrap().wearers[i].dark_immunity_turn.is_some());
                }
            }
        }
    }

    #[test]
    fn dark_matter_counts_immune_but_not_defeated_enemies() {
        let p = Prepared::against_enemies(&[Character::Soul.spec().unwrap()],
            &[Enemy::Bear; 4], 500).unwrap()
            .with_runes(&[equipment(RuneSet::DarkMatter, 4), vec![], vec![], vec![], vec![]])
            .unwrap();
        let mut b = Battle::new(&p, 0, None);
        b.ensure_timeline().unwrap();
        b.units[4].hp = 0;
        b.rune_state.as_mut().unwrap().wearers[3].dark_immunity_turn = Some(0);
        let before = b.timeline.as_ref().unwrap().progress_at_now(1).unwrap();
        b.rune_ultimate(0);
        let after = b.timeline.as_ref().unwrap().progress_at_now(1).unwrap();
        assert_eq!((before.n * after.d - after.n * before.d) * 100, 80 * before.d * after.d);
        let turns = &b.rune_state.as_ref().unwrap().wearers;
        assert!(turns[1].dark_immunity_turn.is_some());
        assert_eq!(turns[3].dark_immunity_turn, Some(0));
        assert!(turns[4].dark_immunity_turn.is_none());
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
        assert_eq!(b.units[0].energy, 60);
        assert!(!b.rune_ready(0, RuneSet::EternalSun));
        b.units[0].turns = 1;
        assert!(!b.rune_ready(0, RuneSet::EternalSun));
        b.units[0].turns = 2;
        assert!(b.rune_ready(0, RuneSet::EternalSun));
    }
}
