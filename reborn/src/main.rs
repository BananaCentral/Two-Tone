use std::time::Instant;
use twotone_reborn::{
    simulate_parallel, Ability, Character, Damage, Enemy, Outcome, Prepared, ResultCache, Rune,
    RuneSet, RuneStat, Shape, Strike, UnitSpec,
};

fn strike(damage: Damage, shape: Shape, quarters: u8) -> Ability {
    Ability::Strike(Strike {
        damage,
        shape,
        quarters,
    })
}

// Synthetic fixtures exercise the engine. These are not roster balance ratings.
fn fixture() -> (Vec<UnitSpec>, Vec<UnitSpec>) {
    let base = UnitSpec {
        hp: 180,
        attack: 32,
        physical_defense: 5,
        magical_defense: 4,
        speed: 25,
        crit_quarters: 40,
        basic: strike(Damage::Physical, Shape::Single, 4),
        skill: strike(Damage::Physical, Shape::Blast, 5),
        ultimate: strike(Damage::Magical, Shape::Aoe, 6),
        ultimate_cost: 100,
        follow_up: None,
        follow_up_charges: 0,
    };
    let allies = vec![
        UnitSpec {
            speed: 35,
            attack: 39,
            ..base
        },
        UnitSpec {
            speed: 30,
            hp: 210,
            skill: Ability::ShieldTeam(20),
            ..base
        },
        UnitSpec {
            speed: 28,
            attack: 25,
            skill: Ability::HealTeam(15),
            ..base
        },
        UnitSpec {
            speed: 20,
            attack: 30,
            follow_up: Some(Strike {
                damage: Damage::True,
                shape: Shape::Single,
                quarters: 2,
            }),
            follow_up_charges: 5,
            ..base
        },
    ];
    let enemies = allies
        .iter()
        .map(|unit| UnitSpec {
            hp: unit.hp + 15,
            attack: unit.attack + 2,
            speed: unit.speed + 1,
            ..*unit
        })
        .collect();
    (allies, enemies)
}

fn main() {
    let mut battles = 10_000usize;
    let mut workers = std::thread::available_parallelism().map_or(1, |n| n.get());
    let args: Vec<_> = std::env::args().skip(1).collect();
    let mut i = 0;
    while i < args.len() {
        let name = &args[i];
        if name == "--help" {
            println!("reborn-bench [--battles N] [--workers N] [--incremental] [--timing] [--exact-timeline] [--characters | --roster | --kit NAME] [--enemies grunt|elite|boss] [--rune NAME]");
            return;
        }
        match name.as_str() {
            "--incremental" | "--timing" | "--exact-timeline" | "--characters" | "--roster" => {
                i += 1;
            }
            "--kit" | "--enemies" | "--rune" => {
                if args.get(i + 1).is_none() {
                    eprintln!("Expected a value after {name}");
                    std::process::exit(2);
                }
                i += 2;
            }
            "--battles" | "--workers" => {
                let value = args
                    .get(i + 1)
                    .and_then(|v| v.parse::<usize>().ok())
                    .filter(|&n| n > 0)
                    .unwrap_or_else(|| {
                        eprintln!("Expected a positive integer after {name}");
                        std::process::exit(2);
                    });
                if name == "--battles" {
                    battles = value;
                } else {
                    workers = value;
                }
                i += 2;
            }
            _ => {
                eprintln!("Unknown argument: {name}");
                std::process::exit(2);
            }
        }
    }
    let mirror = args.iter().any(|a| a == "--characters");
    let roster_mode = args.iter().any(|a| a == "--roster");
    let enemy_formation = args.iter().position(|a| a == "--enemies").map(|i| {
        match args[i + 1].to_ascii_lowercase().as_str() {
            "grunt" => vec![Enemy::Monkey; 5],
            "elite" => vec![Enemy::Tiger, Enemy::Unicorn, Enemy::Monkey, Enemy::Slime],
            "boss" => vec![Enemy::Bear, Enemy::Tiger, Enemy::Goblin, Enemy::Slime],
            _ => {
                eprintln!("Unknown enemy formation: {}", args[i + 1]);
                std::process::exit(2);
            }
        }
    });
    let rune = args.iter().position(|a| a == "--rune").map(|i| {
        match args[i + 1].to_ascii_lowercase().as_str() {
            "amplify" => RuneSet::Amplify,
            "recycle" => RuneSet::Recycle,
            "aftermath" => RuneSet::Aftermath,
            "unity" => RuneSet::Unity,
            "dark_matter" => RuneSet::DarkMatter,
            "eternal_sun" => RuneSet::EternalSun,
            "thorns" => RuneSet::Thorns,
            "sharpness" => RuneSet::Sharpness,
            "guiding_light" => RuneSet::GuidingLight,
            "adaptability" => RuneSet::Adaptability,
            _ => {
                eprintln!("Unknown rune: {}", args[i + 1]);
                std::process::exit(2);
            }
        }
    });
    let kit = args.iter().position(|a| a == "--kit").map(|i| {
        match args[i + 1].to_ascii_lowercase().as_str() {
            "soul" => Character::Soul,
            "dawn" => Character::Dawn,
            "dylan" => Character::Dylan,
            "luna" => Character::Luna,
            "logan" => Character::Logan,
            "lily" => Character::Lily,
            "tsunade" => Character::Tsunade,
            "angel" => Character::Angel,
            "aurora" => Character::Aurora,
            "shade" => Character::Shade,
            "zero" => Character::Zero,
            _ => {
                eprintln!("Unknown character: {}", args[i + 1]);
                std::process::exit(2);
            }
        }
    });
    let real = mirror || roster_mode;
    if ((real || kit.is_some()) && args.iter().any(|a| a == "--timing"))
        || (mirror && roster_mode)
        || (real && kit.is_some())
    {
        eprintln!("Select only one of --characters, --roster, --kit, and --timing");
        std::process::exit(2);
    }
    if (enemy_formation.is_some() && (!real || kit.is_some()))
        || ((enemy_formation.is_some() || rune.is_some())
            && args.iter().any(|a| a == "--incremental"))
    {
        eprintln!("Enemy fixtures require --characters or --roster; incremental mode requires a base fixture");
        std::process::exit(2);
    }
    let (roster, enemy_roster) = if roster_mode {
        (
            vec![
                Character::Logan,
                Character::Lily,
                Character::Tsunade,
                Character::Angel,
            ],
            vec![
                Character::Aurora,
                Character::Shade,
                Character::Zero,
                Character::Soul,
                Character::Luna,
            ],
        )
    } else {
        let roster = vec![
            Character::Soul,
            Character::Dawn,
            Character::Dylan,
            Character::Luna,
        ];
        let enemies = roster.iter().rev().copied().collect::<Vec<_>>();
        (roster, enemies)
    };
    let (mut allies, mut enemies) = if real {
        (
            roster.iter().map(|c| c.spec().unwrap()).collect(),
            enemy_roster.iter().map(|c| c.spec().unwrap()).collect(),
        )
    } else {
        fixture()
    };
    if let Some(character) = kit {
        allies[0] = character.spec().unwrap();
    }
    let timing = args.iter().any(|a| a == "--timing");
    if timing {
        allies[0].skill = Ability::AdvanceAlly(200);
        allies[1].skill = Ability::SpeedSelf {
            percent_quarters: 100,
            turns: 2,
        };
        allies[2].ultimate = Ability::StunEnemy(1);
        enemies[0].skill = Ability::SlowEnemy {
            percent_quarters: 100,
            turns: 2,
        };
        enemies[1].ultimate = Ability::DelayEnemy(200);
    }
    let mut prep = if let Some(formation) = &enemy_formation {
        Prepared::against_enemies(&allies, formation, 500).expect("valid enemy fixture")
    } else {
        Prepared::new(&allies, &enemies, 500).expect("valid fixture")
    };
    let exact = args.iter().any(|a| a == "--exact-timeline");
    if real {
        let mut characters: Vec<_> = roster.clone();
        if let Some(formation) = &enemy_formation {
            characters.extend(vec![Character::Generic; formation.len()]);
        } else {
            characters.extend(enemy_roster.iter().copied());
        }
        prep = prep.with_characters(&characters).expect("valid roster");
    } else if let Some(character) = kit {
        let mut characters = vec![Character::Generic; allies.len() + enemies.len()];
        characters[0] = character;
        prep = prep.with_characters(&characters).expect("valid kit");
    }
    if let Some(set) = rune {
        let enemy_count = enemy_formation.as_ref().map_or(enemies.len(), Vec::len);
        let mut equipment = vec![Vec::new(); allies.len() + enemy_count];
        for slot in equipment.iter_mut().take(allies.len()) {
            *slot = (0..4).map(|i| {
                let mut rune = Rune {
                    set,
                    stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense]
                };
                rune.stats.swap(0, i);
                rune
            }).collect();
        }
        prep = prep.with_runes(&equipment).expect("valid rune fixture");
    }
    if exact {
        prep = prep.with_exact_timeline();
    }
    let seeds: Vec<_> = (0..battles as u64).collect();
    let start = Instant::now();
    let results = simulate_parallel(&prep, &seeds, workers);
    let elapsed = start.elapsed().as_secs_f64();
    let wins = results
        .iter()
        .filter(|r| r.outcome == Outcome::AllyWin)
        .count();
    let limits = results
        .iter()
        .filter(|r| r.outcome == Outcome::Limit)
        .count();
    let errors = results
        .iter()
        .filter(|r| matches!(r.outcome, Outcome::Stalled | Outcome::TimingError))
        .count();
    let turns: u64 = results.iter().map(|r| u64::from(r.turns)).sum();
    println!(
        "{} cold benchmark | battles={battles} workers={workers} timing_effects={timing} exact_timeline={exact}",
        if kit.is_some() { "Individual kit with synthetic teams" } else if roster_mode { "Phase 1 combat slice" } else if real { "Four-character mirror" } else { "Synthetic" }
    );
    println!(
        "elapsed={elapsed:.4}s battles/s={:.0} wins={wins} limits={limits} errors={errors} turns={turns}",
        battles as f64 / elapsed
    );
    for (seed, result) in seeds
        .iter()
        .zip(&results)
        .filter(|(_, result)| matches!(result.outcome, Outcome::Stalled | Outcome::TimingError))
        .take(10)
    {
        eprintln!(
            "seed={seed} outcome={:?} turns={}",
            result.outcome, result.turns
        );
    }
    if args.iter().any(|a| a == "--incremental") {
        let mut cache = ResultCache::default();
        let (_, first) = cache.evaluate(&prep, &seeds);
        let start = Instant::now();
        let (_, repeat) = cache.evaluate(&prep, &seeds);
        println!(
            "repeat: {:?}, elapsed={:.4}s",
            repeat,
            start.elapsed().as_secs_f64()
        );
        let mut changed = allies.clone();
        changed[0].attack += 1;
        let mut edited = Prepared::new(&changed, &enemies, 500).expect("valid edit");
        if real {
            let characters: Vec<_> = roster.iter().chain(enemy_roster.iter()).copied().collect();
            edited = edited.with_characters(&characters).expect("valid roster");
        } else if let Some(character) = kit {
            let mut characters = vec![Character::Generic; allies.len() + enemies.len()];
            characters[0] = character;
            edited = edited.with_characters(&characters).expect("valid kit");
        }
        let start = Instant::now();
        let (_, edit) = cache.evaluate(&edited, &seeds);
        println!(
            "edited participating unit: {:?}, elapsed={:.4}s",
            edit,
            start.elapsed().as_secs_f64()
        );
        println!("initial cache fill: {:?}", first);
    }
}
