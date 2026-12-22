//! Compare ordinary simulation, detailed tracing and structural validation.
use std::hint::black_box;
use std::time::Instant;
use twotone_reborn::{
    detailed_trace, simulate, validate_trace, Character, Enemy, Outcome, Prepared, RatingProfile,
    Rune, RuneSet, RuneStat,
};

fn fixtures() -> Vec<Prepared> {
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
    let enemies = [Enemy::Bear, Enemy::Tiger, Enemy::Monkey, Enemy::Goblin];
    teams
        .iter()
        .map(|team| {
            let specs = team.map(|c| c.spec().unwrap());
            let mut characters = team.to_vec();
            characters.extend([Character::Generic; 4]);
            let mut gear = vec![
                vec![
                    Rune {
                        set: RuneSet::Sharpness,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                    },
                    Rune {
                        set: RuneSet::Thorns,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                    },
                    Rune {
                        set: RuneSet::Sharpness,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                    },
                    Rune {
                        set: RuneSet::Thorns,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                    },
                ];
                4
            ];
            for slots in &mut gear {
                for (i, rune) in slots.iter_mut().enumerate() {
                    rune.stats.swap(0, i);
                }
            }
            gear.extend(vec![Vec::new(); 4]);
            Prepared::against_enemies(&specs, &enemies, 10_000)
                .unwrap()
                .with_characters(&characters)
                .unwrap()
                .with_runes(&gear)
                .unwrap()
                .with_rating_profile(RatingProfile::Balanced)
                .unwrap()
        })
        .collect()
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let parse = |i: usize, default: u64| {
        args.get(i).map_or(default, |s| {
            s.parse::<u64>()
                .ok()
                .filter(|n| *n > 0)
                .expect("expected a positive integer")
        })
    };
    let seeds = parse(0, 100);
    let rounds = parse(1, 3);
    let fixtures = fixtures();
    let mut times = [Vec::new(), Vec::new(), Vec::new()];
    let mut expected = None;
    for round in 0..rounds {
        // Rotate order to reduce systematic warmup and load bias.
        for offset in 0..3 {
            let mode = ((round + offset) % 3) as usize;
            let start = Instant::now();
            let mut checksum = 0u64;
            for prep in &fixtures {
                for seed in 0..seeds {
                    let result = if mode == 0 {
                        simulate(black_box(prep), seed)
                    } else {
                        let (result, events) = detailed_trace(black_box(prep), seed, "profile");
                        if mode == 2 {
                            validate_trace(&events).expect("trace validation failed");
                        }
                        black_box(events);
                        result
                    };
                    assert!(matches!(
                        result.outcome,
                        Outcome::AllyWin | Outcome::EnemyWin
                    ));
                    checksum = checksum.wrapping_mul(31).wrapping_add(
                        u64::from(result.turns) * 2 + u64::from(result.outcome == Outcome::AllyWin),
                    );
                }
            }
            times[mode].push(start.elapsed().as_secs_f64());
            if let Some(expected) = expected {
                assert_eq!(checksum, expected, "outcomes differ between modes");
            } else {
                expected = Some(checksum);
            }
        }
    }
    println!(
        "Battles per round: {} | rounds: {rounds}",
        seeds * fixtures.len() as u64
    );
    for (name, mut samples) in ["normal", "detailed", "detailed + validation"]
        .into_iter()
        .zip(times)
    {
        samples.sort_by(f64::total_cmp);
        println!(
            "{name}: median {:.4} s, samples {:?}",
            samples[samples.len() / 2],
            samples
        );
    }
    println!("Result checksums matched.");
}
