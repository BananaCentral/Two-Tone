//! C ABI for the Python shortlist coordinator. Handles own immutable preparations.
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
const RUNES: [RuneSet; 9] = [
    RuneSet::Amplify,
    RuneSet::Recycle,
    RuneSet::Aftermath,
    RuneSet::Unity,
    RuneSet::DarkMatter,
    RuneSet::EternalSun,
    RuneSet::Thorns,
    RuneSet::Sharpness,
    RuneSet::ArmoredAssault,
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
    2
}

/// Input arrays contain valid pointers for their indicated lengths. Each ally has
/// exactly four runes encoded as (set, main, sub, sub, sub).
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
        for chunk in slice::from_raw_parts(equipment, allies * 20).as_chunks::<20>().0 {
            let mut runes = Vec::new();
            for r in chunk.as_chunks::<5>().0 {
                runes.push(Rune {
                    set: *RUNES.get(r[0] as usize)?,
                    stats: [
                        *STATS.get(r[1] as usize)?,
                        *STATS.get(r[2] as usize)?,
                        *STATS.get(r[3] as usize)?,
                        *STATS.get(r[4] as usize)?,
                    ],
                });
            }
            equipment_by_unit.push(runes);
        }
        let specs = chars.iter().map(|c| c.spec()).collect::<Option<Vec<_>>>()?;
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
