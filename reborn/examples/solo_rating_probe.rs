//! Isolate individual kits and enemy behavior for distribution diagnostics.
use twotone_reborn::{simulate, Character, Enemy, Outcome, Prepared, RatingProfile};

fn main() {
    let count = std::env::args()
        .nth(1)
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(100);
    for (name, character) in [
        ("soul", Character::Soul),
        ("dawn", Character::Dawn),
        ("dylan", Character::Dylan),
        ("luna", Character::Luna),
        ("logan", Character::Logan),
        ("lily", Character::Lily),
        ("tsunade", Character::Tsunade),
        ("angel", Character::Angel),
        ("aurora", Character::Aurora),
        ("shade", Character::Shade),
    ] {
        for (enemy_name, enemy) in [
            ("monkey", Enemy::Monkey),
            ("tiger", Enemy::Tiger),
            ("bear", Enemy::Bear),
        ] {
            for (profile_name, profile) in [
                ("basic_focused", RatingProfile::BasicFocused),
                ("skill_focused", RatingProfile::SkillFocused),
                ("balanced", RatingProfile::Balanced),
            ] {
                let prep = Prepared::against_enemies(&[character.spec().unwrap()], &[enemy], 10000)
                    .unwrap()
                    .with_characters(&[character, Character::Generic])
                    .unwrap()
                    .with_rating_profile(profile)
                    .unwrap();
                for seed in 0..count {
                    let result = simulate(&prep, seed);
                    let win = match result.outcome {
                        Outcome::AllyWin => 1,
                        Outcome::EnemyWin => 0,
                        other => panic!("incomplete battle: {other:?}"),
                    };
                    println!(
                        "{name} {enemy_name} {profile_name} {seed} {win} {}",
                        result.turns
                    );
                }
            }
        }
    }
}
