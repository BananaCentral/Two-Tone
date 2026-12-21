use std::time::Instant;
use twotone_reborn::{
    simulate_parallel, Ability, Character, Damage, Outcome, Prepared, ResultCache, Shape, Strike,
    UnitSpec,
};

fn strike(damage: Damage, shape: Shape, quarters: u8, distributed: bool) -> Ability {
    Ability::Strike(Strike {
        damage,
        shape,
        quarters,
        distributed,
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
        basic: strike(Damage::Physical, Shape::Single, 4, false),
        skill: strike(Damage::Physical, Shape::Blast, 5, false),
        ultimate: strike(Damage::Magical, Shape::Aoe, 6, false),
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
                distributed: false,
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
            println!("reborn-bench [--battles N] [--workers N] [--incremental] [--timing] [--exact-timeline] [--characters]");
            return;
        }
        match name.as_str() {
            "--incremental" | "--timing" | "--exact-timeline" | "--characters" => {
                i += 1;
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
    let real = args.iter().any(|a| a == "--characters");
    if real && args.iter().any(|a| a == "--timing") {
        eprintln!("--characters and --timing select different fixtures");
        std::process::exit(2);
    }
    let roster = [
        Character::Soul,
        Character::Dawn,
        Character::Dylan,
        Character::Luna,
    ];
    let (mut allies, mut enemies) = if real {
        let allies: Vec<_> = roster.iter().map(|c| c.spec().unwrap()).collect();
        let enemies = allies.iter().rev().copied().collect();
        (allies, enemies)
    } else {
        fixture()
    };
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
    let mut prep = Prepared::new(&allies, &enemies, 500).expect("valid fixture");
    let exact = args.iter().any(|a| a == "--exact-timeline");
    if real {
        let characters: Vec<_> = roster.iter().chain(roster.iter().rev()).copied().collect();
        prep = prep.with_characters(&characters).expect("valid roster");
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
        if real { "Four-character mirror" } else { "Synthetic" }
    );
    println!(
        "elapsed={elapsed:.4}s battles/s={:.0} wins={wins} limits={limits} errors={errors} turns={turns}",
        battles as f64 / elapsed
    );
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
            let characters: Vec<_> = roster.iter().chain(roster.iter().rev()).copied().collect();
            edited = edited.with_characters(&characters).expect("valid roster");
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
