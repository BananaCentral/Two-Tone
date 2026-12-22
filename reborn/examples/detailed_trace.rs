//! Print a seeded Phase 1 battle as JSON Lines.
use twotone_reborn::{detailed_trace, Character, Enemy, Prepared, RatingProfile};

fn main() {
    let seed = std::env::args()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    let characters = [
        Character::Soul,
        Character::Dawn,
        Character::Dylan,
        Character::Luna,
    ];
    let allies = characters.map(|c| c.spec().unwrap());
    let enemies = [Enemy::Bear, Enemy::Tiger, Enemy::Monkey, Enemy::Goblin];
    let prep = Prepared::against_enemies(&allies, &enemies, 10_000)
        .unwrap()
        .with_characters(&[
            characters[0],
            characters[1],
            characters[2],
            characters[3],
            Character::Generic,
            Character::Generic,
            Character::Generic,
            Character::Generic,
        ])
        .unwrap()
        .with_rating_profile(RatingProfile::Balanced)
        .unwrap();
    let (_, events) = detailed_trace(&prep, seed, &format!("example-{seed}"));
    for event in events {
        println!("{}", event.to_json());
    }
}
