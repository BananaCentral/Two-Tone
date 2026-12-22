//! Emit per-seed results for the matched Python/Rust rating-policy probe.
use twotone_reborn::{
    simulate, Character, Enemy, Outcome, Prepared, RatingProfile, Rune, RuneSet, RuneStat,
};

fn main() {
    let count = std::env::args()
        .nth(1)
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(100);
    let loadout = std::env::args().nth(2).unwrap_or_else(|| "mixed".into());
    let sets = match loadout.as_str() {
        "mixed" => [
            RuneSet::Sharpness,
            RuneSet::Sharpness,
            RuneSet::Thorns,
            RuneSet::Thorns,
        ],
        "stats_only" => [
            RuneSet::Amplify,
            RuneSet::Recycle,
            RuneSet::Unity,
            RuneSet::Thorns,
        ],
        "sharpness" => [RuneSet::Sharpness; 4],
        "thorns" => [RuneSet::Thorns; 4],
        _ => panic!("unknown loadout: {loadout}"),
    };
    let teams = [
        [
            Character::Soul,
            Character::Dawn,
            Character::Dylan,
            Character::Luna,
        ],
        [
            Character::Logan,
            Character::Lily,
            Character::Tsunade,
            Character::Angel,
        ],
        [
            Character::Aurora,
            Character::Shade,
            Character::Soul,
            Character::Luna,
        ],
    ];
    let encounters = if std::env::args().nth(3).as_deref() == Some("all") {
        vec![
            vec![Enemy::Monkey; 5],
            vec![Enemy::Goblin; 5],
            vec![Enemy::Slime; 5],
            vec![Enemy::Tiger, Enemy::Unicorn, Enemy::Monkey, Enemy::Goblin],
            vec![Enemy::Tiger, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
            vec![Enemy::Tiger, Enemy::Unicorn, Enemy::Slime, Enemy::Monkey],
            vec![Enemy::Bear, Enemy::Tiger, Enemy::Monkey, Enemy::Goblin],
            vec![Enemy::Bear, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
            vec![Enemy::Bear, Enemy::Tiger, Enemy::Slime, Enemy::Monkey],
        ]
    } else {
        vec![
            vec![Enemy::Tiger, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
            vec![Enemy::Bear, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
        ]
    };
    let ally_equipment: Vec<Vec<Rune>> = (0..4)
        .map(|_| {
            (0..4).map(|i| {
                let mut rune = Rune {
                    set: sets[i],
                    stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense],
                };
                rune.stats.swap(0, i);
                rune
            }).collect::<Vec<_>>()
        })
        .collect();
    for (team_index, team) in teams.iter().enumerate() {
        let specs = team.map(|c| c.spec().unwrap());
        for (encounter_index, enemies) in encounters.iter().enumerate() {
            for (name, profile) in [
                ("basic_focused", RatingProfile::BasicFocused),
                ("skill_focused", RatingProfile::SkillFocused),
                ("balanced", RatingProfile::Balanced),
            ] {
                let mut characters = team.to_vec();
                characters.extend(vec![Character::Generic; enemies.len()]);
                let mut equipment = ally_equipment.clone();
                equipment.extend(vec![Vec::new(); enemies.len()]);
                let prep = Prepared::against_enemies(&specs, enemies, 10_000)
                    .unwrap()
                    .with_characters(&characters)
                    .unwrap()
                    .with_runes(&equipment)
                    .unwrap()
                    .with_rating_profile(profile)
                    .unwrap();
                for seed in 0..count {
                    let result = simulate(&prep, seed);
                    let outcome = match result.outcome {
                        Outcome::AllyWin => "win",
                        Outcome::EnemyWin => "loss",
                        _ => panic!("incomplete battle at seed {seed}: {:?}", result.outcome),
                    };
                    println!(
                        "{team_index} {encounter_index} {name} {seed} {outcome} {}",
                        result.turns
                    );
                }
            }
        }
    }
}
