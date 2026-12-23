//! C ABI for the performance coordinator. Handles own immutable preparations.
use crate::{
    simulate, Character, Enemy, Outcome, Prepared, RatingProfile, Rune, RuneSet, RuneStat,
};
use std::{
    panic::{catch_unwind, AssertUnwindSafe},
    slice,
};

const CHARACTERS: [Character; 10] = [
    Character::Soul,
    Character::Dawn,
    Character::Dylan,
    Character::Luna,
    Character::Logan,
    Character::Lily,
    Character::Tsunade,
    Character::Angel,
    Character::Aurora,
    Character::Shade,
];
const ENEMIES: [Enemy; 6] = [
    Enemy::Monkey,
    Enemy::Goblin,
    Enemy::Slime,
    Enemy::Tiger,
    Enemy::Unicorn,
    Enemy::Bear,
];
const RUNES: [RuneSet; 8] = [
    RuneSet::Amplify,
    RuneSet::Recycle,
    RuneSet::Aftermath,
    RuneSet::Unity,
    RuneSet::DarkMatter,
    RuneSet::EternalSun,
    RuneSet::Thorns,
    RuneSet::Sharpness,
];
const STATS: [RuneStat; 6] = [
    RuneStat::Hp,
    RuneStat::Attack,
    RuneStat::PhysicalDefense,
    RuneStat::MagicalDefense,
    RuneStat::Speed,
    RuneStat::CriticalChance,
];

#[no_mangle]
pub extern "C" fn reborn_abi_version() -> u32 {
    4
}

fn add_bonus(unit: &mut crate::UnitSpec, stat: RuneStat, bonus: u16) {
    match stat {
        RuneStat::Hp => unit.hp += i32::from(bonus),
        RuneStat::Attack => unit.attack += i32::from(bonus),
        RuneStat::PhysicalDefense => unit.physical_defense += i32::from(bonus),
        RuneStat::MagicalDefense => unit.magical_defense += i32::from(bonus),
        RuneStat::Speed => unit.speed += i32::from(bonus),
        RuneStat::CriticalChance => {
            unit.crit_quarters = unit.crit_quarters.saturating_add(bonus).min(400)
        }
    }
}

/// Add an isolated stat probe to an unequipped ally before running battles.
/// The handle must be live and exclusively owned during this call.
#[no_mangle]
pub unsafe extern "C" fn reborn_add_stat_units(
    handle: *mut Prepared,
    ally: usize,
    stat: u8,
    units: u8,
) -> i32 {
    if handle.is_null() || units > 5 {
        return -1;
    }
    let Some(&stat) = STATS.get(stat as usize) else {
        return -1;
    };
    let prep = &mut *handle;
    if ally >= prep.split {
        return -1;
    }
    add_bonus(
        &mut prep.units[ally],
        stat,
        stat.rune_bonus(false) * u16::from(units),
    );
    0
}

/// Input arrays contain valid pointers for their indicated lengths. Each ally has
/// exactly four runes encoded as (set, main, sub, sub, sub). Set 255
/// applies the stats without a set bonus. An all-255 piece is empty.
#[no_mangle]
pub unsafe extern "C" fn reborn_prepare(
    characters: *const u8,
    allies: usize,
    enemies: *const u8,
    foes: usize,
    equipment: *const u8,
    profile: u8,
) -> *mut Prepared {
    if characters.is_null()
        || enemies.is_null()
        || equipment.is_null()
        || !(1..=4).contains(&allies)
        || !(1..=5).contains(&foes)
    {
        return std::ptr::null_mut();
    }
    catch_unwind(AssertUnwindSafe(|| {
        let chars = slice::from_raw_parts(characters, allies)
            .iter()
            .map(|&i| CHARACTERS.get(i as usize).copied())
            .collect::<Option<Vec<_>>>()?;
        let foes = slice::from_raw_parts(enemies, foes)
            .iter()
            .map(|&i| ENEMIES.get(i as usize).copied())
            .collect::<Option<Vec<_>>>()?;
        let profile = *[
            RatingProfile::BasicFocused,
            RatingProfile::SkillFocused,
            RatingProfile::Balanced,
        ]
        .get(profile as usize)?;
        let mut equipment_by_unit = Vec::new();
        let mut specs = chars.iter().map(|c| c.spec()).collect::<Option<Vec<_>>>()?;
        for chunk in slice::from_raw_parts(equipment, allies * 20)
            .as_chunks::<20>()
            .0
        {
            let mut runes = Vec::new();
            let unit = &mut specs[equipment_by_unit.len()];
            let mut mains = 0u8;
            for r in chunk.as_chunks::<5>().0 {
                if *r == [255; 5] {
                    continue;
                }
                let stats = [
                    *STATS.get(r[1] as usize)?,
                    *STATS.get(r[2] as usize)?,
                    *STATS.get(r[3] as usize)?,
                    *STATS.get(r[4] as usize)?,
                ];
                let bit = 1u8 << stats[0] as usize;
                if mains & bit != 0
                    || stats
                        .iter()
                        .enumerate()
                        .any(|(i, stat)| stats[..i].contains(stat))
                {
                    return None;
                }
                mains |= bit;
                if r[0] == 255 {
                    for (i, stat) in stats.into_iter().enumerate() {
                        let bonus = stat.rune_bonus(i == 0);
                        add_bonus(unit, stat, bonus);
                    }
                    continue;
                }
                runes.push(Rune {
                    set: *RUNES.get(r[0] as usize)?,
                    stats,
                });
            }
            equipment_by_unit.push(runes);
        }
        let mut all_chars = chars;
        all_chars.extend(vec![Character::Generic; foes.len()]);
        equipment_by_unit.extend(vec![Vec::new(); foes.len()]);
        let prep = Prepared::against_enemies(&specs, &foes, 10_000)
            .ok()?
            .with_characters(&all_chars)
            .ok()?
            .with_runes(&equipment_by_unit)
            .ok()?
            .with_rating_profile(profile)
            .ok()?;
        Some(Box::into_raw(Box::new(prep)))
    }))
    .ok()
    .flatten()
    .unwrap_or(std::ptr::null_mut())
}

/// The handle must be live and originate from reborn_prepare.
#[no_mangle]
pub unsafe extern "C" fn reborn_run(
    handle: *const Prepared,
    seeds: *const u64,
    count: usize,
    results: *mut u8,
) -> i32 {
    if handle.is_null() || seeds.is_null() || results.is_null() {
        return -1;
    }
    catch_unwind(AssertUnwindSafe(|| {
        let prep = &*handle;
        for (&seed, result) in slice::from_raw_parts(seeds, count)
            .iter()
            .zip(slice::from_raw_parts_mut(results, count))
        {
            *result = match simulate(prep, seed).outcome {
                Outcome::AllyWin => 1,
                Outcome::EnemyWin => 0,
                _ => 2,
            };
        }
    }))
    .map_or(-1, |_| 0)
}

/// Release a handle exactly once after all runs have completed.
#[no_mangle]
pub unsafe extern "C" fn reborn_free(handle: *mut Prepared) {
    if !handle.is_null() {
        drop(Box::from_raw(handle));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolated_stat_units_match_rune_bonuses() {
        let chars = [0];
        let foes = [0];
        let gear = [255u8; 20];
        unsafe {
            for (index, stat) in STATS.iter().copied().enumerate() {
                for units in 0..=5 {
                    let handle =
                        reborn_prepare(chars.as_ptr(), 1, foes.as_ptr(), 1, gear.as_ptr(), 2);
                    assert!(!handle.is_null());
                    let mut expected = Character::Soul.spec().unwrap();
                    add_bonus(
                        &mut expected,
                        stat,
                        stat.rune_bonus(false) * u16::from(units),
                    );
                    assert_eq!(reborn_add_stat_units(handle, 0, index as u8, units), 0);
                    assert_eq!((&(*handle).units)[0], expected);
                    assert_eq!(reborn_add_stat_units(handle, 1, 0, 1), -1);
                    assert_eq!(reborn_add_stat_units(handle, 0, 6, 1), -1);
                    assert_eq!(reborn_add_stat_units(handle, 0, 0, 6), -1);
                    reborn_free(handle);
                }
            }
        }
    }

    #[test]
    fn neutral_and_empty_equipment_preserve_stats_without_set_effects() {
        let chars = [0];
        let foes = [0];
        let mut gear = [
            255, 0, 1, 2, 4, 255, 1, 0, 2, 4, 255, 2, 0, 1, 4, 255, 4, 0, 1, 2,
        ];
        let prepare = |gear: &[u8; 20]| unsafe {
            let ptr = reborn_prepare(chars.as_ptr(), 1, foes.as_ptr(), 1, gear.as_ptr(), 2);
            assert!(!ptr.is_null());
            Box::from_raw(ptr)
        };
        let neutral = prepare(&gear);
        for piece in gear.as_chunks_mut::<5>().0 {
            piece[0] = 7;
        }
        let sharpness = prepare(&gear);
        assert_eq!(neutral.units, sharpness.units);
        assert_ne!(neutral.runes, sharpness.runes);
        gear.fill(255);
        let empty = prepare(&gear);
        assert_eq!(empty.units[0], Character::Soul.spec().unwrap());
        assert_ne!(neutral.units, empty.units);
    }
}
