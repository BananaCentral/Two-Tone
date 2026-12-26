//! Opt-in structured trace projection. Simulation never allocates these records
//! unless a detailed trace is requested.
use super::{Battle, Damage, Event, Prepared, Shape};
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq)]
pub struct StateChange {
    pub field: &'static str,
    pub before: i64,
    pub after: i64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Duration {
    pub remaining: u32,
    pub unit: &'static str,
    pub value: u32,
    pub tick_at: &'static str,
}

#[derive(Clone, Debug, PartialEq)]
pub struct ExactRatio {
    pub numerator: String,
    pub denominator: String,
}

#[derive(Clone, Debug, PartialEq)]
pub struct DetailedEvent {
    pub schema_version: u32,
    pub battle_id: String,
    pub event_id: u64,
    pub sequence: u64,
    pub turn_id: u64,
    pub cycle_number: u64,
    pub cycle_id: u64,
    pub effect_instance_id: Option<u64>,
    pub rotation_value: Option<ExactRatio>,
    pub action_progress: Option<ExactRatio>,
    pub progress_before: Option<ExactRatio>,
    pub progress_after: Option<ExactRatio>,
    pub event_type: &'static str,
    pub outcome: Option<&'static str>,
    pub mechanic_id: &'static str,
    pub actor_id: Option<usize>,
    pub credit_source_id: Option<usize>,
    pub target_id: Option<usize>,
    pub tags: Vec<&'static str>,
    pub caused_by: Vec<u64>,
    pub amount: BTreeMap<&'static str, i64>,
    pub state_change: Option<StateChange>,
    pub duration: Option<Duration>,
    pub damage_type: Option<&'static str>,
    pub target_shape: Option<&'static str>,
    pub damage_distribution: Option<&'static str>,
    pub multiplier_quarters: Option<u32>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct UnitTraceTotals {
    pub damage: i64,
    pub healing: i64,
    pub knockouts: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TraceSummary {
    pub outcome: &'static str,
    pub turns: u32,
    pub units: BTreeMap<usize, UnitTraceTotals>,
}

pub(super) type Statuses = BTreeMap<(usize, &'static str), (i64, u32)>;

#[derive(Default)]
pub(super) struct TraceTokens {
    pub glow: [u64; super::MAX_UNITS],
    pub bleed: [u64; super::MAX_UNITS],
}

impl Battle<'_, '_> {
    #[inline]
    pub(super) fn trace_progress(&self, target: usize) -> Option<(String, String)> {
        self.trace.as_ref()?;
        if let Some(timeline) = self.wide_timeline.as_ref() {
            let p = timeline.progress_at_now(target);
            Some((p.numer().to_string(), p.denom().to_string()))
        } else {
            let p = self.timeline.as_ref()?.progress_at_now(target)?;
            Some((p.n.to_string(), p.d.to_string()))
        }
    }

    fn status_values(&self, target: usize) -> Statuses {
        let mut out = Statuses::new();
        self.character_statuses(target, &mut out);
        self.extended_statuses(target, &mut out);
        self.enemy_statuses(target, &mut out);
        self.rune_statuses(target, &mut out);
        out
    }

    // Capture changes at the mutation site so unrelated effects cannot inherit
    // the current action's source. The ordinary simulation takes the fast path.
    #[inline]
    pub(super) fn status_edit<T>(
        &mut self,
        source: usize,
        target: usize,
        transition: &'static str,
        refresh: Option<&'static str>,
        apply: impl FnOnce(&mut Self) -> T,
    ) -> T {
        if self.trace.is_none() {
            return apply(self);
        }
        let before = self.status_values(target);
        let result = apply(self);
        let after = self.status_values(target);
        for key in before
            .keys()
            .chain(after.keys())
            .collect::<std::collections::BTreeSet<_>>()
        {
            let old = before.get(key).copied().unwrap_or((0, 0));
            let new = after.get(key).copied().unwrap_or((0, 0));
            if old == new && (old.0 == 0 || refresh != Some(key.1)) {
                continue;
            }
            let kind = if old.0 == 0 {
                "status.applied"
            } else if new.0 == 0 {
                if transition == "status.ticked" {
                    "status.expired"
                } else {
                    "status.removed"
                }
            } else {
                transition
            };
            self.trace.as_mut().unwrap().push(Event::StatusChanged {
                source,
                target,
                mechanic: key.1,
                before: old.0,
                after: new.0,
                remaining: new.1,
                transition: kind,
            });
        }
        result
    }

    #[inline]
    pub(super) fn status_grant<T>(
        &mut self,
        source: usize,
        target: usize,
        mechanic: &'static str,
        apply: impl FnOnce(&mut Self) -> T,
    ) -> T {
        self.status_edit(source, target, "status.refreshed", Some(mechanic), apply)
    }

    #[inline]
    pub(super) fn trace_shield_change(
        &mut self,
        source: usize,
        target: usize,
        before: i64,
        after: i64,
    ) {
        if self.trace.is_some() && before != after {
            super::emit(
                &mut self.trace,
                Event::ShieldChanged {
                    source,
                    target,
                    before,
                    after,
                },
            );
        }
    }

    #[inline]
    pub(super) fn trace_speed_status(
        &mut self,
        effect: super::SpeedEffect,
        transition: &'static str,
        previous_quarters: i32,
    ) {
        if effect.trace_token == 0 {
            return;
        }
        let percent = |q: i32| i64::from(q.signum()) * super::rounded(i64::from(q).abs(), 4);
        let slow = effect.percent_quarters < 0;
        let ended = matches!(transition, "status.expired" | "status.removed");
        super::emit(
            &mut self.trace,
            Event::StackStatus {
                token: effect.trace_token,
                actor: if matches!(
                    transition,
                    "status.applied" | "status.refreshed" | "status.removed"
                ) {
                    effect.source
                } else {
                    effect.target
                },
                source: effect.source,
                target: effect.target,
                mechanic: if slow {
                    "status.slow"
                } else {
                    "status.speed_boost"
                },
                tag: if slow {
                    "effect.slow"
                } else {
                    "effect.speed_boost"
                },
                transition,
                before: percent(previous_quarters),
                after: if ended {
                    0
                } else {
                    percent(effect.percent_quarters)
                },
                remaining: if ended {
                    0
                } else {
                    u32::from(effect.remaining)
                },
                value: u32::from(effect.duration),
                tick_at: "turn_end",
            },
        );
    }

    #[inline]
    pub(super) fn next_trace_status_token(&mut self) -> u64 {
        if self.trace.is_none() {
            return 0;
        }
        self.trace_status_serial += 1;
        self.trace_status_serial
    }

    pub(super) fn emit_turn_timing(&mut self, actor: usize) {
        let speed = self.current_speed(actor);
        let ratio = super::Ratio::new(
            i128::from(super::speed_rate(speed)),
            i128::from(super::RATE_UNITS_PER_CYCLE),
        ).unwrap();
        let progress = if let Some(timeline) = self.wide_timeline.as_ref() {
            let p = timeline.progress_at_now(actor);
            (p.numer().to_string(), p.denom().to_string())
        } else if let Some(timeline) = self.timeline.as_ref() {
            let Some(p) = timeline.progress_at_now(actor) else {
                return;
            };
            (p.n.to_string(), p.d.to_string())
        } else {
            ("0".into(), "1".into())
        };
        self.trace.as_mut().unwrap().push(Event::TurnTiming {
            rotation: (ratio.n as u32, ratio.d as u32),
            progress,
        });
    }

    pub(super) fn traced_action<T>(
        &mut self,
        source: usize,
        mechanic: &'static str,
        run: impl FnOnce(&mut Self) -> T,
    ) -> T {
        if self.trace.is_none() {
            return run(self);
        }
        self.trace
            .as_mut()
            .unwrap()
            .push(Event::ActionStarted { source, mechanic });
        let result = run(self);
        self.trace.as_mut().unwrap().push(Event::ActionFinished);
        result
    }
}

fn damage_name(d: Damage) -> &'static str {
    match d {
        Damage::Physical => "physical",
        Damage::Magical => "magical",
        Damage::Mixed | Damage::MixedTrue => "mixed",
        Damage::True => "true",
    }
}
fn damage_tag(name: &str) -> &'static str {
    match name {
        "physical" => "damage.physical",
        "magical" => "damage.magical",
        "mixed" => "damage.mixed",
        _ => "damage.true",
    }
}

fn shape_name(s: Shape) -> &'static str {
    match s {
        Shape::Single => "single",
        Shape::Blast => "blast",
        Shape::Aoe => "aoe",
    }
}

/// Produce a causal, versioned trace. IDs are unique within the supplied battle ID.
pub fn detailed_trace(
    prep: &Prepared,
    seed: u64,
    battle_id: &str,
) -> (super::ResultData, Vec<DetailedEvent>) {
    let (result, events) = super::trace_battle(prep, seed);
    let mut out: Vec<DetailedEvent> = Vec::new();
    let mut stack = Vec::<u64>::new();
    let mut stack_hits = Vec::<bool>::new();
    let mut instances = BTreeMap::<(usize, &'static str), u64>::new();
    let mut stack_instances = BTreeMap::<u64, u64>::new();
    let mut duration_values = BTreeMap::<u64, u32>::new();
    let mut last_damage = BTreeMap::<usize, u64>::new();
    let mut last_status_tick = BTreeMap::<(usize, usize, &'static str), u64>::new();
    let (mut turn, mut cycle) = (0, 1);
    for event in events {
        if let Event::ActionFinished = event {
            if let Some(id) = stack.pop() {
                let index = id as usize - 1;
                let hit = stack_hits.pop().unwrap_or(false);
                if hit {
                    if let Some(parent) = stack_hits.last_mut() {
                        *parent = true;
                    }
                }
                out[index].outcome = Some(if hit { "hit" } else { "resolved" });
            }
            continue;
        }
        if let Event::TurnTiming {
            rotation,
            ref progress,
        } = event
        {
            if let Some(last) = out.last_mut() {
                let last: &mut DetailedEvent = last;
                last.rotation_value = Some(ExactRatio {
                    numerator: rotation.0.to_string(),
                    denominator: rotation.1.to_string(),
                });
                last.action_progress = Some(ExactRatio {
                    numerator: progress.0.clone(),
                    denominator: progress.1.clone(),
                });
            }
            continue;
        }
        if matches!(event, Event::Damage { .. } | Event::Shield { .. }) {
            continue;
        }
        let mut row = DetailedEvent {
            schema_version: 2,
            battle_id: battle_id.to_owned(),
            event_id: out.len() as u64 + 1,
            sequence: out.len() as u64 + 1,
            turn_id: turn,
            cycle_number: cycle,
            cycle_id: cycle,
            effect_instance_id: None,
            rotation_value: None,
            action_progress: None,
            progress_before: None,
            progress_after: None,
            event_type: "effect.resolved",
            outcome: None,
            mechanic_id: "system.combat",
            actor_id: None,
            credit_source_id: None,
            target_id: None,
            tags: Vec::new(),
            caused_by: stack.last().copied().into_iter().collect(),
            amount: BTreeMap::new(),
            state_change: None,
            duration: None,
            damage_type: None,
            target_shape: None,
            damage_distribution: None,
            multiplier_quarters: None,
        };
        let mut begin = false;
        match event {
            Event::BattleStarted => {
                row.event_type = "battle.started";
                row.tags.push("domain.battle");
            }
            Event::BattleFinished { outcome, turns } => {
                row.event_type = "battle.finished";
                row.tags.push("domain.battle");
                row.outcome = Some(match outcome {
                    super::Outcome::AllyWin => "ally_win",
                    super::Outcome::EnemyWin => "enemy_win",
                    super::Outcome::Limit => "limit",
                    super::Outcome::Stalled => "stalled",
                    super::Outcome::TimingError => "timing_error",
                });
                row.amount.insert("turns", i64::from(turns));
            }
            Event::CycleStarted(n) => {
                cycle = n;
                row.cycle_number = n;
                row.cycle_id = n;
                row.event_type = "cycle.started";
                row.tags.push("domain.turn_order");
            }
            Event::CycleEnded(_) => {
                row.event_type = "cycle.ended";
                row.tags.push("domain.turn_order");
            }
            Event::Turn(i) => {
                turn += 1;
                row.turn_id = turn;
                row.actor_id = Some(i);
                row.event_type = "turn.started";
                row.tags.push("domain.turn_order");
            }
            Event::TurnEnded(i) => {
                row.actor_id = Some(i);
                row.event_type = "turn.ended";
                row.tags.push("domain.turn_order");
            }
            Event::TurnSkipped(i) => {
                row.actor_id = Some(i);
                row.event_type = "action.resolved";
                row.mechanic_id = "combat.trigger";
                row.outcome = Some("blocked");
                row.tags.extend(["domain.action", "trigger.turn_start"]);
            }
            Event::ActionStarted { source, mechanic } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.mechanic_id = mechanic;
                row.event_type = "action.resolved";
                row.outcome = Some("resolved");
                row.tags.extend(["domain.action", "trigger.action"]);
                begin = true;
            }
            Event::HitResolved {
                source,
                target,
                damage,
                shape,
                distributed,
                quarters,
                calculated,
                after_defense,
                vulnerability,
                final_damage,
                lost,
                absorbed,
                critical,
                hp_before,
                attack,
                amplification,
                critical_multiplier_percent,
            } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.event_type = "health.damage";
                row.mechanic_id = stack
                    .iter()
                    .rev()
                    .filter_map(|id| out.get(*id as usize - 1))
                    .map(|e: &DetailedEvent| e.mechanic_id)
                    .find(|name| {
                        *name != "attack.resolve"
                            && !name.starts_with("turn.")
                            && *name != "character.turn"
                            && *name != "enemy.turn"
                    })
                    .unwrap_or("attack.damage");
                row.damage_type = Some(damage_name(damage));
                row.target_shape = Some(shape_name(shape));
                row.damage_distribution = Some(if distributed { "distributed" } else { "full" });
                row.multiplier_quarters = Some(quarters);
                row.tags
                    .extend(["domain.health", "effect.damage", "metric.hp_loss"]);
                row.tags.push(damage_tag(damage_name(damage)));
                row.tags.push(if source == target {
                    "target.self"
                } else if (source < prep.split) == (target < prep.split) {
                    "target.ally"
                } else {
                    "target.enemy"
                });
                row.tags.push(match shape {
                    Shape::Single => "target.single",
                    Shape::Blast => "target.blast",
                    Shape::Aoe => "target.aoe",
                });
                row.tags.push(if distributed {
                    "distribution.distributed"
                } else {
                    "distribution.full"
                });
                row.tags.push("trigger.action");
                if critical {
                    row.tags.push("effect.critical");
                    row.amount.insert(
                        "critical_multiplier_percent",
                        i64::from(critical_multiplier_percent),
                    );
                }
                row.state_change = Some(StateChange {
                    field: "current_hp",
                    before: hp_before,
                    after: hp_before - lost,
                });
                for (key, value) in [
                    ("attacker_attack", attack),
                    ("amplification_percent", i64::from(amplification)),
                    ("calculated", calculated),
                    ("prevented", (calculated - after_defense).max(0)),
                    ("after_defense", after_defense),
                    ("vulnerability_percent", vulnerability),
                    (
                        "vulnerability_bonus",
                        super::rounded(after_defense * (100 + vulnerability), 100) - after_defense,
                    ),
                    ("final_before_hp_cap", final_damage),
                    ("applied", lost),
                    ("shield_absorbed", absorbed),
                    ("overkill", (final_damage - absorbed - lost).max(0)),
                ] {
                    row.amount.insert(key, value);
                }
            }
            Event::ResourceChanged {
                source,
                target,
                resource,
                before,
                after,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.event_type = "resource.changed";
                row.mechanic_id = resource;
                row.tags.push("domain.resource");
                row.state_change = Some(StateChange {
                    field: resource,
                    before,
                    after,
                });
            }
            Event::StatusChanged {
                source,
                target,
                mechanic,
                before,
                after,
                remaining,
                transition,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = mechanic;
                row.event_type = transition;
                let key = (target, mechanic);
                let instance = if before == 0 {
                    let id = row.event_id;
                    instances.insert(key, id);
                    id
                } else {
                    instances.get(&key).copied().unwrap_or(row.event_id)
                };
                row.effect_instance_id = Some(instance);
                if instance != row.event_id {
                    row.caused_by.push(instance);
                    row.credit_source_id = out
                        .get(instance as usize - 1)
                        .and_then(|e: &DetailedEvent| e.actor_id);
                }
                if after == 0 {
                    instances.remove(&key);
                }
                row.tags.push("domain.status");
                row.state_change = Some(StateChange {
                    field: mechanic,
                    before,
                    after,
                });
                if after != 0 {
                    let policy = super::mechanic_definition(mechanic)
                        .and_then(|d| d.duration_policy)
                        .unwrap_or("until_consumed");
                    let value = *duration_values.entry(instance).or_insert(remaining);
                    let tick_at = match policy {
                        "target_turn_start" => "turn_start",
                        "target_turn_end" | "owner_turn" => "turn_end",
                        _ => "none",
                    };
                    row.duration = Some(Duration {
                        remaining,
                        unit: if remaining > 0 {
                            "target_turns"
                        } else {
                            policy
                        },
                        value,
                        tick_at,
                    });
                }
            }
            Event::TimedStatus {
                actor,
                source,
                target,
                mechanic,
                parent,
                tag,
                transition,
                before,
                after,
                remaining,
                tick_at,
            } => {
                row.actor_id = Some(actor);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = mechanic;
                row.event_type = transition;
                row.tags.extend(["domain.status", tag]);
                let key = (target, mechanic);
                let instance = if transition == "status.applied" {
                    instances.insert(key, row.event_id);
                    row.event_id
                } else {
                    instances.get(&key).copied().unwrap_or(row.event_id)
                };
                row.effect_instance_id = Some(instance);
                if instance != row.event_id {
                    row.caused_by.push(instance);
                }
                if let Some(parent_id) = parent.and_then(|p| instances.get(&(target, p))) {
                    if !row.caused_by.contains(parent_id) {
                        row.caused_by.push(*parent_id);
                    }
                }
                row.state_change = Some(StateChange {
                    field: mechanic,
                    before,
                    after,
                });
                row.duration = Some(Duration {
                    remaining,
                    unit: "target_turns",
                    value: 2,
                    tick_at,
                });
            }
            Event::StackStatus {
                token,
                actor,
                source,
                target,
                mechanic,
                tag,
                transition,
                before,
                after,
                remaining,
                value,
                tick_at,
            } => {
                row.actor_id = Some(actor);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = mechanic;
                row.event_type = transition;
                row.tags.extend(["domain.status", tag]);
                if mechanic == "status.physical_shred" {
                    row.tags.extend(["effect.shred", "effect.physical_shred"]);
                } else if mechanic == "status.magical_shred" {
                    row.tags.extend(["effect.shred", "effect.magical_shred"]);
                }
                let instance = if transition == "status.applied" {
                    stack_instances.insert(token, row.event_id);
                    row.event_id
                } else {
                    stack_instances.get(&token).copied().unwrap_or(row.event_id)
                };
                row.effect_instance_id = Some(instance);
                if instance != row.event_id {
                    row.caused_by.push(instance);
                }
                if transition == "status.expired" || transition == "status.removed" {
                    stack_instances.remove(&token);
                }
                row.state_change = Some(StateChange {
                    field: mechanic,
                    before,
                    after,
                });
                row.duration = Some(Duration {
                    remaining,
                    value,
                    unit: "target_turns",
                    tick_at,
                });
                if transition == "status.ticked" {
                    last_status_tick.insert((target, source, mechanic), row.event_id);
                }
            }
            Event::Heal {
                source,
                target,
                requested,
                amount,
                before,
            } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.event_type = "health.heal";
                row.mechanic_id = "health.heal";
                row.tags
                    .extend(["domain.health", "effect.heal", "metric.hp_restored"]);
                row.amount.insert("requested", requested);
                row.amount.insert("applied", amount);
                row.amount.insert("unapplied", requested - amount);
                row.state_change = Some(StateChange {
                    field: "current_hp",
                    before,
                    after: before + amount,
                });
            }
            Event::Shield { target, amount } => {
                row.target_id = Some(target);
                row.event_type = "status.applied";
                row.mechanic_id = "shield";
                row.tags.extend(["domain.status", "effect.shield"]);
                row.amount.insert("applied", amount);
            }
            Event::ShieldChanged {
                source,
                target,
                before,
                after,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = "shield";
                row.event_type = if before == 0 {
                    "status.applied"
                } else if after == 0 {
                    "status.removed"
                } else {
                    "status.refreshed"
                };
                row.tags.extend(["domain.status", "effect.shield"]);
                let key = (target, "shield");
                let instance = if before == 0 {
                    instances.insert(key, row.event_id);
                    row.event_id
                } else {
                    instances.get(&key).copied().unwrap_or(row.event_id)
                };
                row.effect_instance_id = Some(instance);
                if instance != row.event_id {
                    row.caused_by.push(instance);
                    row.credit_source_id = out
                        .get(instance as usize - 1)
                        .and_then(|e: &DetailedEvent| e.actor_id);
                } else {
                    row.credit_source_id = Some(source);
                }
                if after == 0 {
                    instances.remove(&key);
                }
                row.state_change = Some(StateChange {
                    field: "shield",
                    before,
                    after,
                });
                row.amount.insert("change", after - before);
                if after < before {
                    if let Some(id) = last_damage.get(&target) {
                        row.caused_by.push(*id);
                    }
                }
            }
            Event::Knockout {
                source,
                target,
                execute,
                hp_before,
            } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.event_type = "unit.knocked_out";
                row.mechanic_id = if execute {
                    "dylan.lethality.execute"
                } else {
                    "unit.knockout"
                };
                row.tags.extend([
                    "domain.health",
                    if execute {
                        "effect.execute"
                    } else {
                        "effect.knockout"
                    },
                    "metric.units_knocked_out",
                ]);
                row.state_change = Some(StateChange {
                    field: "current_hp",
                    before: hp_before,
                    after: 0,
                });
                if let Some(id) = last_damage.get(&target) {
                    row.caused_by.push(*id);
                }
            }
            Event::CharacterEffect {
                source,
                target,
                effect,
                value,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = effect;
                let (domain, effect_tag) = match effect {
                    "dylan.lethality.mark" | "luna.ricochet.mark" | "luna.exposed" => {
                        ("domain.status", "effect.mark")
                    }
                    "dawn.sponsor" | "soul.enhance" | "rune.amplify" => {
                        ("domain.status", "effect.amplification")
                    }
                    "lily.magical_shred" | "aurora.magical_shred" | "tsunade.physical_shred" | "slime.residue" => {
                        ("domain.status", "effect.debuff")
                    }
                    "rune.thorns.shield" => ("domain.status", "effect.shield"),
                    "rune.unity.advance_quarters" => ("domain.turn_order", "effect.action_advance"),
                    "rune.dark_matter" => ("domain.turn_order", "effect.action_delay"),
                    "rune.cooldown" => ("domain.status", "effect.cooldown"),
                    "luna.meteor_shower.charge" | "soul.follow_up.refill" => {
                        ("domain.resource", "effect.buff")
                    }
                    _ => ("domain.status", "effect.buff"),
                };
                row.tags.extend([domain, effect_tag, "trigger.passive"]);
                if matches!(effect, "lily.magical_shred" | "aurora.magical_shred") {
                    row.tags.extend(["effect.shred", "effect.magical_shred"]);
                } else if effect == "tsunade.physical_shred" {
                    row.tags.extend(["effect.shred", "effect.physical_shred"]);
                }
                row.credit_source_id = Some(source);
                row.amount.insert("value", value);
            }
            Event::DerivedDamage {
                source,
                target,
                effect,
                hp_lost,
                hp_before,
                final_damage,
                absorbed,
                basis,
                critical,
            } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = effect;
                row.event_type = "health.damage";
                let parent = stack.iter().rev().nth(1).copied();
                let direct: Vec<_> = out
                    .iter()
                    .filter(|e: &&DetailedEvent| {
                        matches!(effect, "luna.ricochet" | "rune.aftermath" | "rune.thorns")
                            && e.multiplier_quarters.is_some()
                            && parent.is_some_and(|p| e.caused_by.contains(&p))
                            && (effect != "rune.thorns"
                                || (e.target_id == Some(source) && e.actor_id == Some(target)))
                    })
                    .collect();
                let kind = if effect == "luna.ricochet" {
                    direct.last().and_then(|e| e.damage_type).unwrap_or("mixed")
                } else if effect == "status.corrosion.tick" {
                    "magical"
                } else {
                    "true"
                };
                row.damage_type = Some(kind);
                row.tags.extend([
                    "domain.health",
                    "effect.damage",
                    "metric.hp_loss",
                    if matches!(effect, "aurora.radiant_glow" | "bleed" | "status.corrosion.tick") {
                        "trigger.status_tick"
                    } else {
                        "trigger.reaction"
                    },
                    damage_tag(kind),
                ]);
                if matches!(effect, "aurora.radiant_glow" | "bleed" | "status.corrosion.tick") {
                    row.tags.push("effect.dot");
                }
                for hit in direct {
                    if !row.caused_by.contains(&hit.event_id) {
                        row.caused_by.push(hit.event_id);
                    }
                }
                if effect == "luna.ricochet" {
                    row.target_shape = Some("aoe");
                    row.damage_distribution = Some("full");
                    if let Some(id) = instances.get(&(target, "luna.ricochet")) {
                        if !row.caused_by.contains(id) {
                            row.caused_by.push(*id);
                        }
                    }
                } else if effect == "rune.aftermath" {
                    row.target_shape = Some("aoe");
                    row.damage_distribution = Some("distributed");
                }
                if matches!(effect, "aurora.radiant_glow" | "bleed" | "status.corrosion.tick") {
                    let status = if effect == "status.corrosion.tick" {
                        "status.corrosion"
                    } else if effect == "bleed" {
                        "status.bleed"
                    } else {
                        "aurora.glow"
                    };
                    if let Some(id) = last_status_tick.get(&(target, source, status)) {
                        row.caused_by.push(*id);
                    }
                }
                if critical {
                    row.tags.push("effect.critical");
                }
                row.amount.insert("applied", hp_lost);
                row.amount.insert("final_before_hp_cap", final_damage);
                row.amount.insert("shield_absorbed", absorbed);
                row.amount
                    .insert("overkill", (final_damage - absorbed - hp_lost).max(0));
                if let Some(basis) = basis {
                    row.amount.insert("source_amount", basis.source_amount);
                    row.amount
                        .insert("source_percent_quarters", i64::from(basis.percent_quarters));
                    row.amount.insert(
                        "source_percent",
                        super::rounded(i64::from(basis.percent_quarters), 4),
                    );
                    row.amount.insert("source_pool", basis.pool);
                }
                row.state_change = Some(StateChange {
                    field: "current_hp",
                    before: hp_before,
                    after: hp_before - hp_lost,
                });
            }
            Event::StunApplied {
                source,
                target,
                turns,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = "status.stun";
                row.event_type = "status.applied";
                row.tags.extend(["domain.status", "effect.control"]);
                instances.insert((target, "status.stun"), row.event_id);
                duration_values.insert(row.event_id, u32::from(turns));
                row.effect_instance_id = Some(row.event_id);
                row.duration = Some(Duration {
                    remaining: u32::from(turns),
                    unit: "target_turns",
                    value: u32::from(turns),
                    tick_at: "turn_start",
                });
            }
            Event::StunRemoved { source, target } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = "status.stun";
                row.event_type = "status.removed";
                row.tags.extend(["domain.status", "effect.control"]);
                if let Some(instance) = instances.get(&(target, "status.stun")).copied() {
                    row.effect_instance_id = Some(instance);
                    row.caused_by.push(instance);
                }
            }
            Event::StunTick {
                source,
                target,
                remaining,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = "status.stun";
                row.event_type = if remaining == 0 {
                    "status.expired"
                } else {
                    "status.ticked"
                };
                row.tags.extend(["domain.status", "effect.control"]);
                if let Some(instance) = instances.get(&(target, "status.stun")).copied() {
                    row.effect_instance_id = Some(instance);
                    row.caused_by.push(instance);
                }
                row.duration = Some(Duration {
                    remaining: u32::from(remaining),
                    unit: "target_turns",
                    value: row
                        .effect_instance_id
                        .and_then(|id| duration_values.get(&id).copied())
                        .unwrap_or(u32::from(remaining)),
                    tick_at: "turn_start",
                });
            }
            Event::ProgressAdjusted {
                target,
                quarters,
                before,
                after,
            } => {
                row.target_id = Some(target);
                row.actor_id = stack
                    .last()
                    .and_then(|id| out.get(*id as usize - 1))
                    .and_then(|e: &DetailedEvent| e.actor_id)
                    .or(Some(target));
                row.event_type = "turn.progress_changed";
                row.mechanic_id = "turn.progress";
                row.tags.extend([
                    "domain.turn_order",
                    if quarters >= 0 {
                        "effect.action_advance"
                    } else {
                        "effect.action_delay"
                    },
                ]);
                row.amount.insert("quarters", i64::from(quarters));
                let ratio = |(numerator, denominator)| ExactRatio {
                    numerator,
                    denominator,
                };
                row.progress_before = before.map(ratio);
                row.progress_after = after.map(ratio);
            }
            Event::SpeedChanged { target, speed } => {
                row.target_id = Some(target);
                row.event_type = "turn.speed_changed";
                row.mechanic_id = "turn.speed";
                row.tags.push("domain.turn_order");
                row.amount.insert("speed", i64::from(speed));
            }
            Event::Ultimate(i) | Event::FollowUp(i) => {
                row.actor_id = Some(i);
                row.event_type = "action.resolved";
                row.outcome = Some("resolved");
                row.mechanic_id = "combat.trigger";
                row.tags.extend(["domain.action", "trigger.reaction"]);
            }
            Event::ActionFinished | Event::Damage { .. } | Event::TurnTiming { .. } => {
                unreachable!()
            }
        }
        if begin {
            stack.push(row.event_id);
            stack_hits.push(false);
        }
        if let Some(definition) = super::mechanic_definition(row.mechanic_id) {
            for &tag in definition.tags {
                if !row.tags.contains(&tag) {
                    row.tags.push(tag);
                }
            }
        }
        if row.event_type == "health.damage" {
            if let Some(hit) = stack_hits.last_mut() {
                *hit = true;
            }
            if let Some(target) = row.target_id {
                last_damage.insert(target, row.event_id);
            }
        }
        out.push(row);
    }
    (result, out)
}

/// Check registry, causal links, status origins, timing and damage invariants.
/// Validation is separate from simulation and is never run by ratings.
pub fn validate_trace(events: &[DetailedEvent]) -> Result<(), String> {
    // The projection also uses action, battle and cooldown domain tags.
    const TAGS: &[&str] = &[
        "domain.action",
        "domain.battle",
        "domain.health",
        "domain.resource",
        "domain.status",
        "domain.turn_order",
        "damage.physical",
        "damage.magical",
        "damage.mixed",
        "damage.true",
        "distribution.full",
        "distribution.distributed",
        "effect.buff",
        "effect.control",
        "effect.cooldown",
        "effect.critical",
        "effect.damage",
        "effect.debuff",
        "effect.heal",
        "effect.mark",
        "effect.shield",
        "effect.dot",
        "effect.amplification",
        "effect.execute",
        "effect.knockout",
        "effect.action_advance",
        "effect.action_delay",
        "effect.shred",
        "effect.physical_shred",
        "effect.magical_shred",
        "effect.slow",
        "effect.speed_boost",
        "metric.hp_loss",
        "metric.hp_restored",
        "metric.units_knocked_out",
        "target.self",
        "target.ally",
        "target.enemy",
        "target.single",
        "target.blast",
        "target.aoe",
        "trigger.action",
        "trigger.passive",
        "trigger.reaction",
        "trigger.status_tick",
        "trigger.turn_start",
    ];
    let Some(first) = events.first() else {
        return Err("empty trace".into());
    };
    if first.event_type != "battle.started" {
        return Err("trace must start with battle.started".into());
    }
    if events.last().map(|e| e.event_type) != Some("battle.finished") {
        return Err("trace must end with battle.finished".into());
    }
    for (index, event) in events.iter().enumerate() {
        let fail = |message: &str| Err(format!("event {}: {message}", index + 1));
        let id = index as u64 + 1;
        if event.schema_version != 2 || event.event_id != id || event.sequence != id {
            return fail("invalid schema version or sequence");
        }
        if event.battle_id != first.battle_id {
            return fail("battle identity changed");
        }
        if !matches!(
            event.event_type,
            "battle.started"
                | "battle.finished"
                | "cycle.started"
                | "cycle.ended"
                | "turn.started"
                | "turn.ended"
                | "turn.progress_changed"
                | "turn.speed_changed"
                | "action.resolved"
                | "effect.resolved"
                | "health.damage"
                | "health.heal"
                | "resource.changed"
                | "status.applied"
                | "status.refreshed"
                | "status.expired"
                | "status.ticked"
                | "status.removed"
                | "unit.knocked_out"
        ) {
            return Err(format!(
                "event {id}: unknown event type {}",
                event.event_type
            ));
        }
        if event.mechanic_id.is_empty() || event.tags.iter().any(|tag| !TAGS.contains(tag)) {
            return fail("empty mechanic or unknown tag");
        }
        let Some(definition) = super::mechanic_definition(event.mechanic_id) else {
            return Err(format!(
                "event {id}: unregistered mechanic {}",
                event.mechanic_id
            ));
        };
        if !definition.event_types.contains(&event.event_type) {
            return Err(format!(
                "event {id}: {} cannot emit {}",
                event.mechanic_id, event.event_type
            ));
        }
        if definition.tags.iter().any(|tag| !event.tags.contains(tag)) {
            return fail("registered mechanic tags missing");
        }
        if event.event_type.starts_with("status.") {
            let Some(instance) = event.effect_instance_id else {
                return fail("status lacks an effect instance");
            };
            if instance == 0 || instance > id {
                return fail("invalid status instance");
            }
            if event.event_type != "status.applied" && instance == id {
                return fail("status transition lacks an earlier application");
            }
            if event.event_type == "status.applied" && instance != id {
                return fail("status application must start its own instance");
            }
            if instance != id {
                let origin = &events[instance as usize - 1];
                if origin.event_type != "status.applied"
                    || origin.mechanic_id != event.mechanic_id
                    || origin.target_id != event.target_id
                {
                    return fail("status instance does not match its application");
                }
            }
        }
        if event
            .caused_by
            .iter()
            .any(|&parent| parent == 0 || parent >= id)
        {
            return fail("causal link must refer to an earlier event");
        }
        if event
            .effect_instance_id
            .is_some_and(|instance| instance == 0 || instance > id)
        {
            return fail("invalid effect instance");
        }
        for ratio in [
            &event.rotation_value,
            &event.action_progress,
            &event.progress_before,
            &event.progress_after,
        ]
        .into_iter()
        .flatten()
        {
            let numerator = ratio.numerator.parse::<num_bigint::BigInt>();
            let denominator = ratio.denominator.parse::<num_bigint::BigInt>();
            if numerator.is_err() || denominator.is_err() || denominator.unwrap() <= 0.into() {
                return fail("invalid exact ratio");
            }
        }
        if event.event_type == "action.resolved" && event.outcome.is_none() {
            return fail("action outcome missing");
        }
        if event.event_type == "turn.progress_changed"
            && (event.progress_before.is_none() || event.progress_after.is_none())
        {
            return fail("progress change lacks exact before and after ratios");
        }
        if event.event_type == "health.damage" {
            let Some(kind) = event.damage_type else {
                return fail("damage type missing");
            };
            if !["physical", "magical", "mixed", "true"].contains(&kind)
                || event
                    .tags
                    .iter()
                    .filter(|t| t.starts_with("damage."))
                    .count()
                    != 1
                || !event.tags.contains(&damage_tag(kind))
            {
                return fail("damage type and tags disagree");
            }
            if event.multiplier_quarters.is_some() {
                let shape = match event.target_shape {
                    Some("single") => "target.single",
                    Some("blast") => "target.blast",
                    Some("aoe") => "target.aoe",
                    _ => return fail("invalid ability shape"),
                };
                let distribution = match event.damage_distribution {
                    Some("full") => "distribution.full",
                    Some("distributed") => "distribution.distributed",
                    _ => return fail("invalid ability distribution"),
                };
                if !event.tags.contains(&shape)
                    || !event.tags.contains(&distribution)
                    || event.multiplier_quarters == Some(0)
                {
                    return fail("ability metadata and tags disagree");
                }
                let Some(change) = &event.state_change else {
                    return fail("ability damage lacks HP change");
                };
                if change.before - change.after != *event.amount.get("applied").unwrap_or(&-1)
                    || change.after < 0
                    || change.after > change.before
                {
                    return fail("HP change disagrees with applied damage");
                }
            }
        }
    }
    Ok(())
}

/// Derive analysis totals from a validated trace. Bulk ratings reduce the
/// same terminal event without retaining the full event history.
pub fn summarize_trace(events: &[DetailedEvent]) -> Result<TraceSummary, String> {
    validate_trace(events)?;
    let end = events.last().unwrap();
    let outcome = end.outcome.ok_or("battle outcome missing")?;
    let turns = end
        .amount
        .get("turns")
        .copied()
        .ok_or("turn count missing")?;
    let turns = u32::try_from(turns).map_err(|_| "invalid turn count")?;
    let mut units = BTreeMap::<usize, UnitTraceTotals>::new();
    for event in events {
        let Some(source) = event.credit_source_id.or(event.actor_id) else {
            continue;
        };
        match event.event_type {
            "health.damage" => {
                units.entry(source).or_default().damage +=
                    event.amount.get("applied").copied().unwrap_or(0)
            }
            "health.heal" => {
                units.entry(source).or_default().healing +=
                    event.amount.get("applied").copied().unwrap_or(0)
            }
            "unit.knocked_out" => units.entry(source).or_default().knockouts += 1,
            _ => {}
        }
    }
    Ok(TraceSummary {
        outcome,
        turns,
        units,
    })
}

fn json_string(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if c < ' ' => {
                use std::fmt::Write;
                write!(&mut out, "\\u{:04x}", c as u32).unwrap();
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

impl DetailedEvent {
    /// Serialize one event as a JSON object suitable for JSON Lines output.
    pub fn to_json(&self) -> String {
        let optional_string = |s: Option<&str>| s.map(json_string).unwrap_or_else(|| "null".into());
        let optional_number =
            |n: Option<usize>| n.map(|n| n.to_string()).unwrap_or_else(|| "null".into());
        let ratio = |r: &Option<ExactRatio>| {
            r.as_ref()
                .map(|r| {
                    format!(
                        "{{\"numerator\":{},\"denominator\":{}}}",
                        json_string(&r.numerator),
                        json_string(&r.denominator)
                    )
                })
                .unwrap_or_else(|| "null".into())
        };
        let tags = self
            .tags
            .iter()
            .map(|s| json_string(s))
            .collect::<Vec<_>>()
            .join(",");
        let causes = self
            .caused_by
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>()
            .join(",");
        let amount = self
            .amount
            .iter()
            .map(|(k, v)| format!("{}:{}", json_string(k), v))
            .collect::<Vec<_>>()
            .join(",");
        let change = self
            .state_change
            .as_ref()
            .map(|c| {
                format!(
                    "{{\"field\":{},\"before\":{},\"after\":{}}}",
                    json_string(c.field),
                    c.before,
                    c.after
                )
            })
            .unwrap_or_else(|| "null".into());
        let duration = self
            .duration
            .as_ref()
            .map(|d| {
                format!(
                    "{{\"remaining\":{},\"value\":{},\"unit\":{},\"tick_at\":{}}}",
                    d.remaining,
                    d.value,
                    json_string(d.unit),
                    json_string(d.tick_at)
                )
            })
            .unwrap_or_else(|| "null".into());
        format!(concat!(
            "{{\"schema_version\":{},\"battle_id\":{},\"event_id\":{},\"sequence\":{},",
            "\"turn_id\":{},\"cycle_id\":{},\"cycle_number\":{},",
            "\"event_type\":{},\"mechanic_id\":{},\"actor_id\":{},\"credit_source_id\":{},\"target_id\":{},",
            "\"outcome\":{},",
            "\"tags\":[{}],\"caused_by\":[{}],\"amount\":{{{}}},\"state_change\":{},\"duration\":{},",
            "\"effect_instance_id\":{},\"rotation_value\":{},\"action_progress\":{},",
            "\"progress_before\":{},\"progress_after\":{},",
            "\"damage_type\":{},\"target_shape\":{},\"damage_distribution\":{},\"multiplier_quarters\":{}}}"),
            self.schema_version, json_string(&self.battle_id), self.event_id, self.sequence,
            self.turn_id, self.cycle_id, self.cycle_number,
            json_string(self.event_type), json_string(self.mechanic_id), optional_number(self.actor_id),
            optional_number(self.credit_source_id), optional_number(self.target_id), optional_string(self.outcome), tags, causes, amount,
            change, duration, self.effect_instance_id.map(|n| n.to_string()).unwrap_or_else(|| "null".into()),
            ratio(&self.rotation_value), ratio(&self.action_progress),
            ratio(&self.progress_before), ratio(&self.progress_after), optional_string(self.damage_type),
            optional_string(self.target_shape), optional_string(self.damage_distribution),
            self.multiplier_quarters.map(|n| n.to_string()).unwrap_or_else(|| "null".into()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Character, Enemy, RatingProfile};

    #[test]
    fn structured_trace_has_valid_causal_links_and_preserves_results() {
        let chars = [Character::Luna, Character::Soul];
        let specs = chars.map(|c| {
            let mut spec = c.spec().unwrap();
            spec.hp *= 6;
            spec
        });
        let enemies = [Enemy::Bear, Enemy::Tiger];
        let mut prep = Prepared::against_enemies(&specs, &enemies, 1000).unwrap();
        for unit in &mut prep.units[2..] {
            unit.hp *= 6;
        }
        let prep = prep.with_characters(&[chars[0], chars[1], Character::Generic, Character::Generic])
            .unwrap()
            .with_rating_profile(RatingProfile::Balanced)
            .unwrap();
        let mut saw_mark = false;
        for seed in 0..10 {
            let (result, events) = detailed_trace(&prep, seed, "trace-test");
            assert_eq!(result, crate::simulate(&prep, seed));
            validate_trace(&events).unwrap();
            let mut invalid = events.clone();
            invalid[0].sequence = 0;
            assert!(validate_trace(&invalid).is_err());
            let mut invalid = events.clone();
            invalid[1].caused_by.push(u64::MAX);
            assert!(validate_trace(&invalid).is_err());
            let mut invalid = events.clone();
            invalid[1].tags.push("unknown.tag");
            assert!(validate_trace(&invalid).is_err());
            assert!(events
                .iter()
                .any(|e| e.event_type == "health.damage" && e.damage_type.is_some()));
            assert!(events.iter().any(|e| e.event_type == "resource.changed"));
            saw_mark |= events
                .iter()
                .any(|e| e.mechanic_id == "luna.ricochet" && e.effect_instance_id.is_some());
            for (i, event) in events.iter().enumerate() {
                assert_eq!(event.event_id, i as u64 + 1);
                assert_eq!(event.sequence, event.event_id);
                assert!(event
                    .caused_by
                    .iter()
                    .all(|id| *id > 0 && *id < event.event_id));
            }
        }
        assert!(saw_mark);
    }
}
