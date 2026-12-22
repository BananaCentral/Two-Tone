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

const COOLDOWN_NAMES: [&str; 9] = [
    "rune.amplify.cooldown",
    "rune.recycle.cooldown",
    "rune.aftermath.cooldown",
    "rune.unity.cooldown",
    "rune.dark_matter.cooldown",
    "rune.eternal_sun.cooldown",
    "rune.thorns.cooldown",
    "rune.sharpness.cooldown",
    "rune.armored_assault.cooldown",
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
    strength: [u8; 9],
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
        for (i, runes) in equipment.iter().enumerate() {
            if runes.len() > 4 {
                return Err("a unit can equip at most four runes");
            }
            let mut counts = [0u8; 9];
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
                            unit.speed = unit.speed.checked_add(bonus).ok_or("rune speed overflow")?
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
    pub(super) fn rune_statuses(&self, i: usize, out: &mut super::trace::Statuses) {
        if let Some(state) = &self.rune_state {
            let wearer = &state.wearers[i];
            if wearer.amplify > 0 {
                out.insert((i, "rune.amplify"), (i64::from(wearer.amplify), 0));
            }
            if wearer.dark_immunity_turn.is_some() {
                let elapsed = self.units[i].turns.saturating_sub(wearer.dark_immunity_turn.unwrap());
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
        if self.rune_ready(actor, RuneSet::Amplify) {
            self.status_grant(actor, actor, "rune.amplify", |b| {
                let w = &mut b.rune_state.as_mut().unwrap().wearers[actor];
                w.amplify = w.amplify.saturating_add(count).min(3);
            });
            self.effect(actor, actor, "rune.amplify", i64::from(count));
        }
        if self.rune_ready(actor, RuneSet::EternalSun) {
            let energy = self.prep.runes[actor].value(RuneSet::EternalSun, 20);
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
            let before = self.units[actor].shield;
            self.units[actor].shield += amount;
            self.trace_shield_change(actor, actor, before, self.units[actor].shield);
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
        // Count immune enemies too. For formations above five, retain the group rate.
        let full = match living {
            1 => 100,
            2..=3 => 80,
            _ => 60,
        };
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
    fn parse_set(name: &str) -> RuneSet {
        match name {
            "amplify" => RuneSet::Amplify,
            "recycle" => RuneSet::Recycle,
            "aftermath" => RuneSet::Aftermath,
            "unity" => RuneSet::Unity,
            "dark_matter" => RuneSet::DarkMatter,
            "eternal_sun" => RuneSet::EternalSun,
            "thorns" => RuneSet::Thorns,
            "sharpness" => RuneSet::Sharpness,
            "armored_assault" => RuneSet::ArmoredAssault,
            _ => panic!("unknown set"),
        }
    }
    #[test]
    fn rune_skill_outcomes_match_python_reference() {
        for line in include_str!("../parity/rune_skills.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<_> = line.split_whitespace().collect();
            let set = parse_set(fields[0]);
            let pieces: usize = fields[1].parse().unwrap();
            let mut actor = Character::Dylan.spec().unwrap();
            actor.crit_quarters = 0;
            let target = super::super::UnitSpec {
                hp: 1000,
                attack: 20,
                physical_defense: 4,
                magical_defense: 6,
                speed: 20,
                crit_quarters: 0,
                ..actor
            };
            let prep = Prepared::new(&[actor], &[target], 500)
                .unwrap()
                .with_characters(&[Character::Dylan, Character::Generic])
                .unwrap()
                .with_runes(&[equipment(set, pieces), vec![]])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.units[0].turns = 1;
            battle.character_turn(0);
            battle.rune_skill_end(0);
            let actual = [
                battle.units[0].hp,
                battle.units[1].hp,
                i64::from(battle.units[0].energy),
                i64::from(battle.sp[0]),
                i64::from(battle.rune_basic_amp(0)),
            ];
            let expected: Vec<i64> = fields[2..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }
    #[test]
    fn rune_rotations_match_python_reference() {
        for line in include_str!("../parity/rune_rotations.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<_> = line.split_whitespace().collect();
            let set = parse_set(fields[0]);
            let pieces = fields[1].parse().unwrap();
            let mut actor = Character::Dylan.spec().unwrap();
            actor.crit_quarters = 0;
            let target = super::super::UnitSpec {
                hp: 1000,
                attack: 20,
                physical_defense: 4,
                magical_defense: 6,
                speed: 20,
                crit_quarters: 0,
                ..actor
            };
            let prep = Prepared::new(&[actor], &[target], 500)
                .unwrap()
                .with_characters(&[Character::Dylan, Character::Generic])
                .unwrap()
                .with_runes(&[equipment(set, pieces), vec![]])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.units[0].turns = 1;
            battle.character_turn(0);
            battle.rune_skill_end(0);
            battle.sp[0] = 0;
            battle.units[0].turns = 2;
            battle.character_turn(0);
            let actual = [
                battle.units[0].hp,
                battle.units[1].hp,
                battle.units[0].shield,
                i64::from(battle.units[0].energy),
                i64::from(battle.sp[0]),
                i64::from(battle.rune_basic_amp(0)),
            ];
            let expected: Vec<i64> = fields[2..].iter().map(|v| v.parse().unwrap()).collect();
            assert_eq!(actual.as_slice(), expected, "{line}");
        }
    }
    #[test]
    fn unity_targets_match_python_reference() {
        for line in include_str!("../parity/unity.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<_> = line.split_whitespace().collect();
            let character = match fields[0] {
                "dawn" => Character::Dawn,
                "logan" => Character::Logan,
                _ => panic!("unknown character"),
            };
            let pieces = fields[1].parse().unwrap();
            let actor = character.spec().unwrap();
            let friend = Character::Soul.spec().unwrap();
            let target = super::super::UnitSpec { hp: 1000, ..friend };
            let prep = Prepared::new(&[actor, friend], &[target], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic, Character::Generic])
                .unwrap()
                .with_runes(&[equipment(RuneSet::Unity, pieces), vec![], vec![]])
                .unwrap();
            let mut events = Vec::new();
            {
                let mut battle = Battle::new(&prep, 0, Some(&mut events));
                battle.units[0].turns = 1;
                battle.character_turn(0);
                battle.rune_skill_end(0);
            }
            let advances: Vec<_> = events
                .iter()
                .filter_map(|event| match event {
                    Event::ProgressAdjusted {
                        target, quarters, ..
                    } => Some((*target, *quarters)),
                    _ => None,
                })
                .collect();
            assert_eq!(
                advances.len(),
                fields[2].parse::<usize>().unwrap(),
                "{line}"
            );
            for (_, quarters) in advances {
                assert_eq!(quarters, fields[3].parse::<i32>().unwrap(), "{line}");
            }
        }
    }
    #[test]
    fn thorns_reflection_matches_python_reference() {
        for line in include_str!("../parity/thorns.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<i64> = line
                .split_whitespace()
                .map(|v| v.parse().unwrap())
                .collect();
            let actor = Character::Dylan.spec().unwrap();
            let enemy = super::super::UnitSpec {
                hp: 1000,
                attack: 100,
                crit_quarters: 0,
                ..actor
            };
            let prep = Prepared::new(&[actor], &[enemy], 500)
                .unwrap()
                .with_characters(&[Character::Dylan, Character::Generic])
                .unwrap()
                .with_runes(&[equipment(RuneSet::Thorns, fields[0] as usize), vec![]])
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            battle.units[0].shield = fields[1];
            let strike = super::super::Strike {
                damage: super::super::Damage::True,
                shape: super::super::Shape::Single,
                quarters: 4,
                distributed: false,
            };
            battle.resolve_targets(1, strike, &[0], 4, 0);
            assert_eq!(
                [
                    battle.units[0].hp,
                    battle.units[0].shield,
                    battle.units[1].hp
                ],
                fields[2..],
                "{line}"
            );
        }
    }
    #[test]
    fn sharpness_and_critical_buffs_match_python_reference() {
        for line in include_str!("../parity/sharpness.txt")
            .lines()
            .filter(|l| !l.starts_with('#'))
        {
            let fields: Vec<usize> = line
                .split_whitespace()
                .map(|v| v.parse().unwrap())
                .collect();
            let actor = Character::Dylan.spec().unwrap();
            let mut allies = vec![actor];
            let mut characters = vec![Character::Dylan];
            let mut equipment_list = vec![(0..fields[0]).map(|i| {
                let mut rune = Rune {
                    set: RuneSet::Sharpness,
                    stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::CriticalChance, RuneStat::PhysicalDefense]
                };
                rune.stats.swap(0, i % 4);
                rune
            }).collect::<Vec<_>>()];
            if fields[1] == 1 {
                allies.push(Character::Shade.spec().unwrap());
                characters.push(Character::Shade);
                equipment_list.push(vec![]);
            }
            let target = super::super::UnitSpec {
                hp: 10000,
                crit_quarters: 0,
                ..actor
            };
            characters.push(Character::Generic);
            equipment_list.push(vec![]);
            let prep = Prepared::new(&allies, &[target], 500)
                .unwrap()
                .with_characters(&characters)
                .unwrap()
                .with_runes(&equipment_list)
                .unwrap();
            let mut battle = Battle::new(&prep, 0, None);
            for turn in 1..=fields[2] {
                battle.sp[0] = 0;
                battle.units[0].turns = turn as u32;
                battle.character_turn(0);
            }
            assert_eq!(usize::from(battle.critical_chance(0)), fields[3], "{line}");
        }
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
        let p = prepared(RuneSet::ArmoredAssault, 4);
        let b = Battle::new(&p, 0, None);
        assert_eq!(b.rune_attack_value(0, 20), 34);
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
    fn dark_matter_scales_with_living_enemies() {
        for (count, full) in [(1, 100), (2, 80), (3, 80), (4, 60), (5, 60)] {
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
