use twotone_reborn::*;

fn unit() -> UnitSpec {
    let strike = Ability::Strike(Strike {
        damage: Damage::Physical,
        shape: Shape::Single,
        quarters: 4,
        distributed: false,
    });
    UnitSpec {
        hp: 100,
        attack: 20,
        physical_defense: 4,
        magical_defense: 4,
        speed: 20,
        crit_quarters: 0,
        basic: strike,
        skill: strike,
        ultimate: strike,
        ultimate_cost: 100,
        follow_up: None,
        follow_up_charges: 0,
    }
}

#[test]
fn input_validation() {
    assert!(Prepared::new(&[], &[unit()], 100).is_err());
    assert!(Prepared::new(&[UnitSpec { speed: 0, ..unit() }], &[unit()], 100).is_err());
    assert!(Prepared::new(&[unit()], &[unit()], 0).is_err());
    assert!(Prepared::new(
        &[UnitSpec {
            crit_quarters: 401,
            ..unit()
        }],
        &[unit()],
        100
    )
    .is_err());
}

#[test]
fn damage_and_timeline_are_traceable() {
    let slow = UnitSpec {
        speed: 10,
        hp: 1000,
        ..unit()
    };
    let fast = UnitSpec {
        speed: 20,
        hp: 1000,
        ..unit()
    };
    let prep = Prepared::new(&[fast], &[slow], 4).unwrap();
    let (result, events) = trace_battle(&prep, 7);
    assert_eq!(result.outcome, Outcome::Limit);
    assert!(events.contains(&Event::Damage {
        source: 0,
        target: 1,
        hp_lost: 16,
        absorbed: 0
    }));
    let turns: Vec<_> = events
        .iter()
        .filter_map(|e| {
            if let Event::Turn(i) = e {
                Some(*i)
            } else {
                None
            }
        })
        .collect();
    // The initial skills use 1.0 multiplier. Speed ties favor formation order.
    assert_eq!(turns, vec![0, 0, 1, 0]);
    assert_eq!(simulate(&prep, 7), result);
}

#[test]
fn parallel_and_trace_agree_for_every_seed() {
    let a = UnitSpec {
        crit_quarters: 93,
        speed: 31,
        ..unit()
    };
    let b = UnitSpec {
        speed: 24,
        ..unit()
    };
    let prep = Prepared::new(&[a, b], &[b, b], 300).unwrap();
    let seeds: Vec<_> = (0..128).collect();
    let serial = simulate_parallel(&prep, &seeds, 1);
    assert_eq!(serial, simulate_parallel(&prep, &seeds, 4));
    for (&seed, result) in seeds.iter().zip(serial) {
        assert_eq!(trace_battle(&prep, seed).0, result);
    }
}

#[test]
fn shield_absorbs_and_follow_up_does_not_recurse() {
    let support = UnitSpec {
        skill: Ability::ShieldTeam(20),
        ..unit()
    };
    let follow = UnitSpec {
        follow_up: Some(Strike {
            damage: Damage::True,
            shape: Shape::Single,
            quarters: 2,
            distributed: false,
        }),
        follow_up_charges: 2,
        ..unit()
    };
    let enemy = UnitSpec {
        hp: 10_000,
        attack: 0,
        ..unit()
    };
    let prep = Prepared::new(&[support, follow], &[enemy], 30).unwrap();
    let (_, events) = trace_battle(&prep, 0);
    assert!(events
        .iter()
        .any(|e| matches!(e, Event::Shield { amount: 20, .. })));
    assert!(events.contains(&Event::FollowUp(1)));
}

#[test]
fn cache_reuses_only_identical_prepared_inputs() {
    let prep = Prepared::new(&[unit()], &[unit()], 100).unwrap();
    let changed = Prepared::new(
        &[UnitSpec {
            attack: 21,
            ..unit()
        }],
        &[unit()],
        100,
    )
    .unwrap();
    let seeds = [1, 2, 3];
    let mut cache = ResultCache::default();
    let (first, counts) = cache.evaluate(&prep, &seeds);
    assert_eq!(
        counts,
        CacheCounts {
            reused: 0,
            simulated: 3
        }
    );
    let (again, counts) = cache.evaluate(&prep, &seeds);
    assert_eq!(first, again);
    assert_eq!(
        counts,
        CacheCounts {
            reused: 3,
            simulated: 0
        }
    );
    let (edited, counts) = cache.evaluate(&changed, &seeds);
    assert_eq!(
        counts,
        CacheCounts {
            reused: 0,
            simulated: 3
        }
    );
    assert_eq!(edited, simulate_parallel(&changed, &seeds, 2));
}
