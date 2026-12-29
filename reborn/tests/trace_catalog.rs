use twotone_reborn::{
    detailed_trace, Character, Enemy, Prepared, RatingProfile, Rune, RuneSet, RuneStat,
};

#[test]
fn roster_and_rune_traces_use_registered_mechanics() {
    use twotone_reborn::validate_trace;
    let sets = [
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
    ];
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
    let enemies = [
        Enemy::Monkey,
        Enemy::Goblin,
        Enemy::Slime,
        Enemy::Tiger,
        Enemy::Unicorn,
        Enemy::Bear,
    ];
    let mut count = 0;
    for team in teams {
        for set in sets {
            for enemy in enemies {
                let specs = team.map(|c| c.spec().unwrap());
                let mut chars = team.to_vec();
                chars.extend([Character::Generic; 4]);
                let mut gear = vec![
                    (0..4).map(|i| {
                        let mut rune = Rune {
                            set,
                            stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                        };
                        rune.stats.swap(0, i);
                        rune
                    }).collect::<Vec<_>>();
                    4
                ];
                gear.extend(vec![Vec::new(); 4]);
                let p = Prepared::against_enemies(&specs, &[enemy; 4], 10000)
                    .unwrap()
                    .with_characters(&chars)
                    .unwrap()
                    .with_runes(&gear)
                    .unwrap()
                    .with_rating_profile(RatingProfile::Balanced)
                    .unwrap();
                for seed in 0..5 {
                    let (result, events) = detailed_trace(&p, seed, "probe");
                    assert_eq!(result, twotone_reborn::simulate(&p, seed));
                    let summary = twotone_reborn::summarize_trace(&events).unwrap();
                    assert_eq!(summary.turns, result.turns);
                    assert_eq!(
                        summary.outcome == "ally_win",
                        result.outcome == twotone_reborn::Outcome::AllyWin
                    );
                    if let Err(e) = validate_trace(&events) {
                        let i = e
                            .strip_prefix("event ")
                            .and_then(|s| s.split(':').next())
                            .and_then(|s| s.parse::<usize>().ok())
                            .unwrap_or(1);
                        panic!(
                            "{:?} {:?} {:?} {}: {} {:?}",
                            team,
                            set,
                            enemy,
                            seed,
                            e,
                            events.get(i - 1)
                        );
                    }
                    count += 1;
                }
            }
        }
    }
    assert_eq!(count, teams.len() * sets.len() * enemies.len() * 5);
}
