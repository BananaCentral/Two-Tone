//! Emit per-seed results for the matched Python/Rust rating-policy probe.
use twotone_reborn::{
    simulate, Character, Enemy, Outcome, Prepared, RatingProfile, Rune, RuneSet, RuneStat,
};

fn main() {
    let count = std::env::args()
        .nth(1)
        .and_then(|s| s.parse::<u64>().ok())
        .unwrap_or(100);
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
    let encounters = [
        [Enemy::Tiger, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
        [Enemy::Bear, Enemy::Unicorn, Enemy::Goblin, Enemy::Slime],
    ];
    let equipment: Vec<Vec<Rune>> = (0..4)
        .map(|_| {
            [
                RuneSet::Sharpness,
                RuneSet::Sharpness,
                RuneSet::Thorns,
                RuneSet::Thorns,
            ]
            .map(|set| Rune {
                set,
                stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed],
            })
            .to_vec()
        })
        .chain((0..4).map(|_| Vec::new()))
        .collect();
    for (team_index, team) in teams.iter().enumerate() {
        let specs = team.map(|c| c.spec().unwrap());
        for (encounter_index, enemies) in encounters.iter().enumerate() {
            for (name, profile) in [
                ("basic_focused", RatingProfile::BasicFocused),
                ("skill_focused", RatingProfile::SkillFocused),
                ("balanced", RatingProfile::Balanced),
            ] {
                let prep = Prepared::against_enemies(&specs, enemies, 10_000)
                    .unwrap()
                    .with_characters(&[
                        team[0],
                        team[1],
                        team[2],
                        team[3],
                        Character::Generic,
                        Character::Generic,
                        Character::Generic,
                        Character::Generic,
                    ])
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
