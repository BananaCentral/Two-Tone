use std::collections::BTreeMap;
use twotone_reborn::{
    detailed_trace, simulate, Character as C, Outcome, Prepared, Rune, RuneSet as R, RuneStat as S,
};
const CH: [C; 11] = [
    C::Soul,
    C::Dawn,
    C::Dylan,
    C::Luna,
    C::Logan,
    C::Lily,
    C::Tsunade,
    C::Angel,
    C::Aurora,
    C::Shade,
    C::Zero,
];
const N: [&str; 11] = [
    "Soul", "Dawn", "Dylan", "Luna", "Logan", "Lily", "Tsunade", "Angel", "Aurora", "Shade", "Zero",
];
const RS: [R; 8] = [
    R::Amplify,
    R::Recycle,
    R::Aftermath,
    R::Unity,
    R::DarkMatter,
    R::EternalSun,
    R::Thorns,
    R::Sharpness,
];
const RN: [&str; 8] = [
    "Amplify",
    "Recycle",
    "Aftermath",
    "Unity",
    "Dark Matter",
    "Eternal Sun",
    "Thorns",
    "Sharpness",
];
const T: [[usize; 4]; 6] = [
    [0, 1, 2, 3],
    [4, 5, 6, 7],
    [8, 9, 10, 3],
    [0, 4, 8, 10],
    [1, 5, 6, 9],
    [2, 3, 7, 10],
];
fn gear(a: R, b: R) -> Vec<Rune> {
    (0..4)
        .map(|i| {
            let mut stats = [S::Hp, S::Attack, S::Speed, S::MagicalDefense];
            stats.swap(0, i);
            Rune {
                set: if i < 2 { a } else { b },
                stats,
            }
        })
        .collect()
}
fn main() {
    let mut builds = Vec::new();
    for i in 0..8 {
        for j in i..8 {
            builds.push((i, j));
        }
    }
    for subject in 0..11 {
        for (bi, &(a, b)) in builds.iter().enumerate() {
            for context in 0..3 {
                let template = T[(subject + context * 2) % T.len()];
                let mut team = vec![subject];
                for n in template.into_iter().chain(0..11) {
                    if !team.contains(&n) && team.len() < 4 {
                        team.push(n);
                    }
                }
                let enemy = T[(subject + context + 3) % T.len()];
                let chars: Vec<C> = team.iter().chain(enemy.iter()).map(|&i| CH[i]).collect();
                let allies: Vec<_> = chars[..4].iter().map(|c| c.spec().unwrap()).collect();
                let foes: Vec<_> = chars[4..].iter().map(|c| c.spec().unwrap()).collect();
                let mut equipment = Vec::new();
                equipment.push(gear(RS[a], RS[b]));
                for i in 1..8 {
                    let x = (i + context + subject) % 8;
                    equipment.push(gear(RS[x], RS[(x + 3) % 8]));
                }
                let prep = Prepared::new(&allies, &foes, 10000)
                    .unwrap()
                    .with_characters(&chars)
                    .unwrap()
                    .with_runes(&equipment)
                    .unwrap();
                let mut wins = 0;
                for seed in 0..8 {
                    match simulate(&prep, seed).outcome {
                        Outcome::AllyWin => wins += 1,
                        Outcome::EnemyWin => (),
                        o => panic!("{o:?}"),
                    }
                }
                println!(
                    "RESULT\t{}\t{} + {}\t{}\t{}\t{}",
                    N[subject],
                    RN[a],
                    RN[b],
                    context,
                    wins,
                    team.iter().map(|&i| N[i]).collect::<Vec<_>>().join(",")
                );
                if bi == 0 || (a == 5 && b == 6) || (a == 7 && b == 7) {
                    let (_, events) = detailed_trace(&prep, 3, "playtest");
                    let mut effects: BTreeMap<&str, (usize, i64)> = BTreeMap::new();
                    for e in events
                        .iter()
                        .filter(|e| e.credit_source_id == Some(0) || e.actor_id == Some(0))
                    {
                        if e.event_type == "health.damage"
                            || e.event_type == "health.heal"
                            || e.event_type == "action.started"
                        {
                            let entry = effects.entry(e.mechanic_id).or_default();
                            entry.0 += 1;
                            entry.1 += e.amount.get("applied").copied().unwrap_or(0);
                        }
                    }
                    println!(
                        "TRACE\t{}\t{} + {}\t{}\t{:?}",
                        N[subject], RN[a], RN[b], context, effects
                    );
                }
            }
        }
    }
}
