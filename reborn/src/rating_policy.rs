//! The three weighted profiles used for rating battles.
use super::{Battle, Character, Shape};

#[derive(Clone, Copy, Debug, Hash, PartialEq, Eq)]
pub enum RatingProfile {
    BasicFocused,
    SkillFocused,
    Balanced,
}

impl RatingProfile {
    fn weights(self) -> (u64, u64, u64) {
        match self {
            Self::BasicFocused => (75, 25, 25),
            Self::SkillFocused => (25, 75, 75),
            Self::Balanced => (50, 50, 50),
        }
    }
}

impl Battle<'_, '_> {
    pub(super) fn rating_skill(&mut self, actor: usize) -> bool {
        let Some(profile) = self.prep.rating_profile else {
            return true;
        };
        let side = self.prep.side(actor);
        let character = self.prep.characters[actor];
        let extra = self.character_state[actor].extra;
        if character == Character::Shade && extra.prison > 0 {
            return true;
        }
        let free = character == Character::Aurora && extra.veil > 0;
        let can_skill = (free || self.sp[side] > 0)
            && (character != Character::Logan
                || self.units[actor].hp
                    > super::rounded(i64::from(self.prep.units[actor].hp) * 20, 100));
        if !can_skill {
            return false;
        }
        let (basic, skill, _) = profile.weights();
        self.action_rng.below(basic + skill) >= basic
    }

    pub(super) fn rating_ultimate(&mut self) -> bool {
        match self.prep.rating_profile {
            Some(profile) => self.action_rng.below(100) < profile.weights().2,
            None => true,
        }
    }

    pub(super) fn rating_enhances(&mut self, actor: usize) -> u32 {
        let available = self.sp[self.prep.side(actor)].min(5);
        if self.prep.rating_profile.is_none() || available == 0 {
            return available;
        }
        let options = [(1, 40), (3, 30), (5, 20)];
        let total: u64 = options
            .iter()
            .filter(|(n, _)| *n <= available)
            .map(|(_, w)| *w)
            .sum();
        let mut roll = self.action_rng.below(total);
        for (n, weight) in options {
            if n <= available {
                if roll < weight {
                    return n;
                }
                roll -= weight;
            }
        }
        unreachable!("one affordable enhance count exists")
    }

    pub(super) fn rating_ally(&mut self, actor: usize) -> Option<usize> {
        if self.prep.rating_profile.is_none() {
            return self.random_living(self.prep.side(actor), Some(actor));
        }
        let side = self.prep.side(actor);
        let highest = self
            .prep
            .range(side)
            .filter(|&i| i != actor && self.units[i].hp > 0)
            .map(|i| self.prep.units[i].attack)
            .max()?;
        let mut choices = [0; super::MAX_TEAM];
        let mut count = 0;
        for i in self.prep.range(side) {
            if i != actor && self.units[i].hp > 0 && self.prep.units[i].attack == highest {
                choices[count] = i;
                count += 1;
            }
        }
        Some(choices[self.target_rng.below(count as u64) as usize])
    }

    /// Returns None for area attacks or for the mechanics-only execution path.
    pub(super) fn rating_target(&mut self, actor: usize, shape: Shape) -> Option<usize> {
        if self.prep.rating_profile.is_none() || shape == Shape::Aoe {
            return None;
        }
        let side = 1 - self.prep.side(actor);
        let mut living = [0; super::MAX_TEAM];
        let mut count = 0;
        for i in self.prep.range(side) {
            if self.units[i].hp > 0 {
                living[count] = i;
                count += 1;
            }
        }
        if count == 0 {
            return None;
        }
        let mut choices = [0; super::MAX_TEAM];
        let mut n = 0;
        if shape == Shape::Blast {
            let score = |center: usize| {
                living[..count]
                    .iter()
                    .filter(|&&i| i.abs_diff(center) <= 1)
                    .count()
            };
            let best = living[..count].iter().map(|&i| score(i)).max().unwrap();
            for &i in &living[..count] {
                if score(i) == best {
                    choices[n] = i;
                    n += 1;
                }
            }
        } else {
            let roll = self.target_rng.below(100);
            let best = if roll < 50 {
                living[..count].iter().map(|&i| self.units[i].hp).min()
            } else if roll < 80 {
                living[..count].iter().map(|&i| self.units[i].hp).max()
            } else {
                None
            };
            for &i in &living[..count] {
                if match best {
                    Some(hp) => self.units[i].hp == hp,
                    None => true,
                } {
                    choices[n] = i;
                    n += 1;
                }
            }
        }
        let chosen = choices[self.target_rng.below(n as u64) as usize];
        self.taunt_target(actor).or(Some(chosen))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Enemy, Prepared};

    #[test]
    fn rating_plans_match_wide_scheduler_with_five_enemies() {
        let team = [
            Character::Soul,
            Character::Dawn,
            Character::Dylan,
            Character::Luna,
        ];
        let mut characters = team.to_vec();
        characters.extend([Character::Generic; 5]);
        let prep = Prepared::against_enemies(
            &team.map(|c| c.spec().unwrap()),
            &[
                Enemy::Tiger,
                Enemy::Unicorn,
                Enemy::Monkey,
                Enemy::Goblin,
                Enemy::Slime,
            ],
            500,
        )
        .unwrap()
        .with_characters(&characters)
        .unwrap();
        for profile in [
            RatingProfile::BasicFocused,
            RatingProfile::SkillFocused,
            RatingProfile::Balanced,
        ] {
            let prep = prep.clone().with_rating_profile(profile).unwrap();
            for seed in 0..100 {
                let (mut narrow_trace, mut wide_trace) = (Vec::new(), Vec::new());
                let narrow = Battle::new(&prep, seed, Some(&mut narrow_trace)).run();
                let wide = Battle::new_with_mode(&prep, seed, Some(&mut wide_trace), true).run();
                assert_eq!(narrow, wide, "seed {seed}");
                assert_eq!(narrow_trace, wide_trace, "seed {seed}");
            }
        }
    }

    #[test]
    fn all_formations_match_fixed_roll_reference() {
        use Enemy::*;
        let lineups = [
            ("monkeys", vec![Monkey; 5]),
            ("goblins", vec![Goblin; 5]),
            ("slimes", vec![Slime; 5]),
            (
                "tiger_unicorn_monkey_goblin",
                vec![Tiger, Unicorn, Monkey, Goblin],
            ),
            (
                "tiger_unicorn_goblin_slime",
                vec![Tiger, Unicorn, Goblin, Slime],
            ),
            (
                "tiger_unicorn_slime_monkey",
                vec![Tiger, Unicorn, Slime, Monkey],
            ),
            (
                "bear_tiger_monkey_goblin",
                vec![Bear, Tiger, Monkey, Goblin],
            ),
            (
                "bear_unicorn_goblin_slime",
                vec![Bear, Unicorn, Goblin, Slime],
            ),
            ("bear_tiger_slime_monkey", vec![Bear, Tiger, Slime, Monkey]),
        ];
        let team = [
            Character::Soul,
            Character::Dawn,
            Character::Dylan,
            Character::Luna,
        ];
        let mut differences = Vec::new();
        for line in include_str!("../parity/rating_formation_cases.txt")
            .lines()
            .skip(1)
        {
            let f: Vec<_> = line.split_whitespace().collect();
            let enemies = &lineups.iter().find(|(name, _)| *name == f[0]).unwrap().1;
            let profile = match f[1] {
                "basic_focused" => RatingProfile::BasicFocused,
                "skill_focused" => RatingProfile::SkillFocused,
                "balanced" => RatingProfile::Balanced,
                _ => panic!("unknown profile"),
            };
            let mut characters = team.to_vec();
            characters.extend(vec![Character::Generic; enemies.len()]);
            let mut prep = Prepared::against_enemies(&team.map(crate::tests::reference_character_spec), enemies, 500)
                .unwrap()
                .with_characters(&characters)
                .unwrap()
                .with_rating_profile(profile)
                .unwrap();
            prep.use_legacy_reference();
            let _guard = crate::tests::FixedRollGuard::new(f[2].parse().unwrap());
            let result = crate::simulate(&prep, 0);
            let outcome = match result.outcome {
                crate::Outcome::AllyWin => "win",
                crate::Outcome::EnemyWin => "loss",
                _ => "limit",
            };
            if outcome != f[3] || result.turns != f[4].parse::<u32>().unwrap() {
                differences.push(format!("{line} -> {outcome} {}", result.turns));
            }
        }
        assert!(
            differences.is_empty(),
            "{} differences: {:?}",
            differences.len(),
            &differences[..differences.len().min(20)]
        );
    }

    #[test]
    fn fixed_roll_team_ratings_match_python() {
        use crate::{Rune, RuneSet, RuneStat};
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
                .into_iter().enumerate().map(|(i, set)| {
                    let mut rune = Rune {
                        set,
                        stats: [RuneStat::Hp, RuneStat::Attack, RuneStat::Speed, RuneStat::PhysicalDefense],
                    };
                    rune.stats.swap(0, i);
                    rune
                }).collect::<Vec<_>>()
            })
            .chain((0..4).map(|_| Vec::new()))
            .collect();
        let mut differences = Vec::new();
        for line in include_str!("../parity/rating_team_cases.txt")
            .lines()
            .skip(1)
        {
            let f: Vec<_> = line.split_whitespace().collect();
            let team = teams[f[0].parse::<usize>().unwrap()];
            let enemy = enemies[f[1].parse::<usize>().unwrap()];
            let profile = match f[2] {
                "basic_focused" => RatingProfile::BasicFocused,
                "skill_focused" => RatingProfile::SkillFocused,
                "balanced" => RatingProfile::Balanced,
                _ => panic!("unknown profile"),
            };
            let mut prep = Prepared::against_enemies(&team.map(crate::tests::reference_character_spec), &enemy, 500)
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
            prep.use_legacy_reference();
            let _guard = crate::tests::FixedRollGuard::new(f[3].parse().unwrap());
            let result = crate::simulate(&prep, 0);
            let outcome = match result.outcome {
                crate::Outcome::AllyWin => "win",
                crate::Outcome::EnemyWin => "loss",
                _ => "limit",
            };
            if outcome != f[4] || result.turns != f[5].parse::<u32>().unwrap() {
                differences.push(format!("{line} -> {outcome} {}", result.turns));
            }
        }
        assert!(
            differences.is_empty(),
            "{} differences: {:?}",
            differences.len(),
            &differences[..differences.len().min(30)]
        );
    }

    #[test]
    fn fixed_roll_rating_cases_match_python() {
        let mut differences = Vec::new();
        for line in include_str!("../parity/rating_cases.txt").lines().skip(1) {
            let fields: Vec<_> = line.split_whitespace().collect();
            let character = match fields[0] {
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
                _ => panic!("unknown character"),
            };
            let enemy = match fields[1] {
                "monkey" => Enemy::Monkey,
                "tiger" => Enemy::Tiger,
                "bear" => Enemy::Bear,
                _ => panic!("unknown enemy"),
            };
            let profile = match fields[2] {
                "basic_focused" => RatingProfile::BasicFocused,
                "skill_focused" => RatingProfile::SkillFocused,
                "balanced" => RatingProfile::Balanced,
                _ => panic!("unknown profile"),
            };
            let mut prep = Prepared::against_enemies(&[crate::tests::reference_character_spec(character)], &[enemy], 500)
                .unwrap()
                .with_characters(&[character, Character::Generic])
                .unwrap()
                .with_rating_profile(profile)
                .unwrap();
            prep.use_legacy_reference();
            let _guard = crate::tests::FixedRollGuard::new(fields[3].parse().unwrap());
            let result = crate::simulate(&prep, 0);
            let outcome = match result.outcome {
                crate::Outcome::AllyWin => "win",
                crate::Outcome::EnemyWin => "loss",
                _ => "limit",
            };
            if outcome != fields[4] || result.turns != fields[5].parse::<u32>().unwrap() {
                differences.push(format!("{line} -> {outcome} {}", result.turns));
            }
        }
        assert!(
            differences.is_empty(),
            "{} differences: {:?}",
            differences.len(),
            &differences[..differences.len().min(30)]
        );
    }

    fn prepared(profile: RatingProfile) -> Prepared {
        let allies = [Character::Soul, Character::Dawn];
        let specs = allies.map(|c| c.spec().unwrap());
        Prepared::against_enemies(&specs, &[Enemy::Monkey, Enemy::Goblin, Enemy::Slime], 1000)
            .unwrap()
            .with_characters(&[
                Character::Soul,
                Character::Dawn,
                Character::Generic,
                Character::Generic,
                Character::Generic,
            ])
            .unwrap()
            .with_rating_profile(profile)
            .unwrap()
    }

    #[test]
    fn profiles_have_expected_action_and_ultimate_rates() {
        for (profile, expected) in [
            (RatingProfile::BasicFocused, 25),
            (RatingProfile::SkillFocused, 75),
            (RatingProfile::Balanced, 50),
        ] {
            let prep = prepared(profile);
            let mut battle = Battle::new(&prep, 123, None);
            let mut skills = 0;
            let mut ultimates = 0;
            for _ in 0..10_000 {
                skills += u32::from(battle.rating_skill(0));
                ultimates += u32::from(battle.rating_ultimate());
            }
            assert!((skills as i32 - expected * 100).abs() < 250);
            assert!((ultimates as i32 - expected * 100).abs() < 250);
            battle.sp[0] = 0;
            assert!(!battle.rating_skill(0));
        }
    }

    #[test]
    fn targeting_and_soul_enhances_respect_eligibility() {
        let prep = prepared(RatingProfile::Balanced);
        let mut battle = Battle::new(&prep, 42, None);
        assert_eq!(battle.rating_ally(1), Some(0));
        for _ in 0..1000 {
            assert_eq!(battle.rating_target(0, Shape::Blast), Some(3));
            assert!([1, 3, 5].contains(&battle.rating_enhances(0)));
        }
        battle.sp[0] = 2;
        assert_eq!(battle.rating_enhances(0), 1);
        battle.units[3].hp = 0;
        assert_ne!(battle.rating_target(0, Shape::Single), Some(3));
    }

    #[test]
    fn rating_runs_are_repeatable() {
        for profile in [
            RatingProfile::BasicFocused,
            RatingProfile::SkillFocused,
            RatingProfile::Balanced,
        ] {
            let prep = prepared(profile);
            for seed in 0..50 {
                assert_eq!(crate::simulate(&prep, seed), crate::simulate(&prep, seed));
            }
        }
    }

    #[test]
    fn rating_turn_ties_are_random_and_scheduler_independent() {
        let ally = Character::Dawn.spec().unwrap();
        let enemy = crate::UnitSpec {
            speed: ally.speed,
            ..Enemy::Monkey.spec()
        };
        let prep = Prepared::new(&[ally], &[enemy], 100)
            .unwrap()
            .with_characters(&[Character::Dawn, Character::Generic])
            .unwrap()
            .with_rating_profile(RatingProfile::Balanced)
            .unwrap();
        let mut counts = [0; 2];
        for seed in 0..1000 {
            let mut fast = Battle::new(&prep, seed, None);
            let mut narrow = Battle::new(&prep, seed, None);
            let mut wide = Battle::new_with_mode(&prep, seed, None, true);
            narrow.ensure_timeline().unwrap();
            wide.ensure_wide_timeline();
            let first = fast.take_turn().unwrap();
            assert_eq!(Some(first), narrow.take_turn());
            assert_eq!(Some(first), wide.take_turn());
            counts[first] += 1;
        }
        assert!(counts.iter().all(|&count| (400..600).contains(&count)));
    }
}
