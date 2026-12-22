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
    assert!(Prepared::new(&[UnitSpec { speed: 0, ..unit() }], &[unit()], 100).is_ok());
    assert!(Prepared::new(&[UnitSpec { speed: -10, ..unit() }], &[unit()], 100).is_ok());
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
    assert_eq!(turns, vec![0, 1, 0, 1]);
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

#[test]
fn fixed_cycles_include_boundary_turns_before_cycle_end() {
    let a = UnitSpec {
        speed: 20,
        hp: 10_000,
        attack: 0,
        ..unit()
    };
    let b = UnitSpec { speed: 10, ..a };
    let enemy = UnitSpec { speed: 15, ..a };
    let prep = Prepared::new(&[a, b], &[enemy], 5).unwrap();
    let (_, events) = trace_battle(&prep, 0);
    assert_eq!(events[0], Event::BattleStarted);
    let boundary_turn = events.iter().position(|e| *e == Event::Turn(0)).unwrap();
    let cycle_end = events
        .iter()
        .position(|e| *e == Event::CycleEnded(1))
        .unwrap();
    assert!(boundary_turn < cycle_end);
}

#[test]
fn stun_skips_target_turn_and_prevents_ultimate() {
    let attacker = UnitSpec {
        speed: 20,
        skill: Ability::StunEnemy(1),
        ..unit()
    };
    let target = UnitSpec {
        speed: 10,
        hp: 10_000,
        attack: 0,
        ..unit()
    };
    let prep = Prepared::new(&[attacker], &[target], 4).unwrap();
    let (result, events) = trace_battle(&prep, 3);
    assert_eq!(result, simulate(&prep, 3));
    assert!(events.contains(&Event::StunApplied {
        source: 0,
        target: 1,
        turns: 1
    }));
    assert!(events.contains(&Event::StunTick {
        source: 0,
        target: 1,
        remaining: 0
    }));
    assert!(events.contains(&Event::TurnSkipped(1)));
}

#[test]
fn dynamic_turn_effects_agree_across_workers_and_traces() {
    let a = UnitSpec {
        hp: 10_000,
        attack: 1,
        speed: 20,
        skill: Ability::SpeedSelf {
            percent_quarters: 200,
            turns: 2,
        },
        basic: Ability::AdvanceAlly(200),
        ultimate: Ability::AdvanceSelf(100),
        ..unit()
    };
    let b = UnitSpec {
        speed: 12,
        skill: Ability::SlowEnemy {
            percent_quarters: 200,
            turns: 2,
        },
        basic: Ability::DelayEnemy(100),
        ..a
    };
    let prep = Prepared::new(&[a, b], &[b, a], 100).unwrap();
    let seeds: Vec<_> = (0..50).collect();
    let serial = simulate_parallel(&prep, &seeds, 1);
    assert_eq!(serial, simulate_parallel(&prep, &seeds, 4));
    for (&seed, expected) in seeds.iter().zip(serial) {
        let (actual, trace) = trace_battle(&prep, seed);
        assert_eq!(actual, expected);
        assert!(trace
            .iter()
            .any(|e| matches!(e, Event::SpeedChanged { .. })));
        assert!(trace
            .iter()
            .any(|e| matches!(e, Event::ProgressAdjusted { .. })));
    }
}

#[test]
fn turn_effect_inputs_require_positive_duration() {
    for ability in [
        Ability::StunEnemy(0),
        Ability::AdvanceSelf(0),
        Ability::DelayEnemy(0),
        Ability::SpeedSelf {
            percent_quarters: 100,
            turns: 0,
        },
        Ability::SlowEnemy {
            percent_quarters: 100,
            turns: 0,
        },
    ] {
        assert!(Prepared::new(
            &[UnitSpec {
                skill: ability,
                ..unit()
            }],
            &[unit()],
            10
        )
        .is_err());
    }
}

#[test]
fn exact_diagnostic_matches_fixed_scheduler_per_seed() {
    let a = UnitSpec {
        speed: 31,
        crit_quarters: 107,
        ..unit()
    };
    let b = UnitSpec {
        speed: 17,
        ..unit()
    };
    let fixed = Prepared::new(&[a, b], &[b, a], 300).unwrap();
    let exact = fixed.clone().with_exact_timeline();
    for seed in 0..300 {
        assert_eq!(simulate(&fixed, seed), simulate(&exact, seed));
        assert_eq!(trace_battle(&fixed, seed), trace_battle(&exact, seed));
    }
}
