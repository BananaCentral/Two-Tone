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
    pub cycle_value: u32,
    pub effect_instance_id: Option<u64>,
    pub rotation_value: Option<ExactRatio>,
    pub action_progress: Option<ExactRatio>,
    pub event_type: &'static str,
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

pub(super) type Statuses = BTreeMap<(usize, &'static str), (i64, u32)>;

impl Battle<'_, '_> {
    pub(super) fn emit_turn_timing(&mut self, actor: usize) {
        let modifier: i64 = self
            .speed_effects
            .iter()
            .filter(|e| e.target == actor)
            .map(|e| i64::from(e.percent_quarters))
            .sum();
        let (base, bonus) = if self.prep.enemies[actor] == Some(super::Enemy::Tiger) {
            (40, 200)
        } else {
            (i64::from(self.prep.units[actor].speed), 0)
        };
        let speed = ((base * (400 + bonus + modifier).max(0) + 200) / 400) as u32;
        let ratio = super::Ratio::new(i128::from(speed), i128::from(self.cycle_value)).unwrap();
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

    pub(super) fn trace_statuses(&self) -> Statuses {
        let mut out = Statuses::new();
        for i in 0..self.prep.units.len() {
            self.character_statuses(i, &mut out);
            self.extended_statuses(i, &mut out);
            self.enemy_statuses(i, &mut out);
            self.rune_statuses(i, &mut out);
            if self.units[i].stunned > 0 {
                out.insert((i, "status.stun"), (1, u32::from(self.units[i].stunned)));
            }
        }
        for effect in &self.speed_effects {
            let key = (
                effect.target,
                if effect.percent_quarters < 0 {
                    "status.slow"
                } else {
                    "status.speed_boost"
                },
            );
            let entry = out.entry(key).or_insert((0, 0));
            entry.0 += i64::from(effect.percent_quarters);
            entry.1 = entry.1.max(u32::from(effect.remaining));
        }
        out
    }

    pub(super) fn trace_sync_statuses(&mut self, source: usize) {
        if self.trace.is_none() {
            return;
        }
        let after = self.trace_statuses();
        let before = self.trace_status_baseline.take().unwrap_or_default();
        for key in before
            .keys()
            .chain(after.keys())
            .collect::<std::collections::BTreeSet<_>>()
        {
            let old = before.get(key).copied().unwrap_or((0, 0));
            let new = after.get(key).copied().unwrap_or((0, 0));
            if old != new {
                self.trace.as_mut().unwrap().push(Event::StatusChanged {
                    source,
                    target: key.0,
                    mechanic: key.1,
                    before: old.0,
                    after: new.0,
                    remaining: new.1,
                });
            }
        }
        self.trace_status_baseline = Some(after);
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
        self.trace_sync_statuses(source);
        self.trace
            .as_mut()
            .unwrap()
            .push(Event::ActionStarted { source, mechanic });
        let result = run(self);
        self.trace_sync_statuses(source);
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
    let mut out = Vec::new();
    let mut stack = Vec::<u64>::new();
    let mut instances = BTreeMap::<(usize, &'static str), u64>::new();
    let (mut turn, mut cycle, mut cycle_value) = (0, 1, 0);
    for event in events {
        if let Event::ActionFinished = event {
            stack.pop();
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
        if matches!(event, Event::Damage { .. }) {
            continue;
        }
        let mut row = DetailedEvent {
            schema_version: 1,
            battle_id: battle_id.to_owned(),
            event_id: out.len() as u64 + 1,
            sequence: out.len() as u64 + 1,
            turn_id: turn,
            cycle_number: cycle,
            cycle_id: cycle,
            cycle_value,
            effect_instance_id: None,
            rotation_value: None,
            action_progress: None,
            event_type: "effect.resolved",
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
            Event::BattleStarted { cycle_value: value } => {
                cycle_value = value;
                row.cycle_value = value;
                row.event_type = "battle.started";
                row.tags.push("domain.battle");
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
            Event::TurnEnded(i) | Event::TurnSkipped(i) => {
                row.actor_id = Some(i);
                row.event_type = "turn.ended";
                row.tags.push("domain.turn_order");
            }
            Event::ActionStarted { source, mechanic } => {
                row.actor_id = Some(source);
                row.credit_source_id = Some(source);
                row.mechanic_id = mechanic;
                row.event_type = "action.resolved";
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
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = mechanic;
                row.event_type = if after == 0 {
                    "status.expired"
                } else if before == 0 {
                    "status.applied"
                } else {
                    "status.refreshed"
                };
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
                }
                if after == 0 {
                    instances.remove(&key);
                }
                let tag = if mechanic.contains("vulnerability")
                    || mechanic.contains("shred")
                    || mechanic.contains("slow")
                {
                    "effect.debuff"
                } else if mechanic.contains("ricochet")
                    || mechanic.contains("exposed")
                    || mechanic.contains("lethality")
                {
                    "effect.mark"
                } else if mechanic.contains("taunt") {
                    "effect.control"
                } else if mechanic.contains("cooldown") {
                    "effect.cooldown"
                } else {
                    "effect.buff"
                };
                row.tags.extend(["domain.status", tag]);
                row.state_change = Some(StateChange {
                    field: mechanic,
                    before,
                    after,
                });
                if remaining > 0 {
                    row.duration = Some(Duration {
                        remaining,
                        unit: "target_turns",
                    });
                }
            }
            Event::Heal { target, amount } => {
                row.target_id = Some(target);
                row.event_type = "health.heal";
                row.mechanic_id = "health.heal";
                row.tags.extend(["domain.health", "effect.heal"]);
                row.amount.insert("applied", amount);
            }
            Event::Shield { target, amount } => {
                row.target_id = Some(target);
                row.event_type = "status.applied";
                row.mechanic_id = "shield";
                row.tags.extend(["domain.status", "effect.shield"]);
                row.amount.insert("applied", amount);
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
                row.tags.extend(["domain.status", "trigger.passive"]);
                row.amount.insert("value", value);
            }
            Event::DerivedDamage {
                source,
                target,
                effect,
                hp_lost,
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
                        e.multiplier_quarters.is_some()
                            && parent.is_some_and(|p| e.caused_by.contains(&p))
                    })
                    .collect();
                let kind = if effect == "luna.ricochet" {
                    direct.last().and_then(|e| e.damage_type).unwrap_or("mixed")
                } else {
                    "true"
                };
                row.damage_type = Some(kind);
                row.tags.extend([
                    "domain.health",
                    "effect.damage",
                    "trigger.reaction",
                    damage_tag(kind),
                ]);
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
                row.amount.insert("applied", hp_lost);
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
                row.duration = Some(Duration {
                    remaining: u32::from(turns),
                    unit: "target_turns",
                });
            }
            Event::StunTick {
                source,
                target,
                remaining,
            } => {
                row.actor_id = Some(source);
                row.target_id = Some(target);
                row.mechanic_id = "status.stun";
                row.event_type = "status.ticked";
                row.tags.extend(["domain.status", "effect.control"]);
                row.duration = Some(Duration {
                    remaining: u32::from(remaining),
                    unit: "target_turns",
                });
            }
            Event::ProgressAdjusted { target, quarters } => {
                row.target_id = Some(target);
                row.event_type = "turn.progress_changed";
                row.mechanic_id = "turn.progress";
                row.tags.push("domain.turn_order");
                row.amount.insert("quarters", i64::from(quarters));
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
                row.mechanic_id = "combat.trigger";
                row.tags.extend(["domain.action", "trigger.reaction"]);
            }
            Event::ActionFinished | Event::Damage { .. } | Event::TurnTiming { .. } => {
                unreachable!()
            }
        }
        if begin {
            stack.push(row.event_id);
        }
        out.push(row);
    }
    (result, out)
}

/// Check structural invariants of the current trace projection.
///
/// This does not certify mechanic registration or complete status lifecycle
/// coverage. Validation is separate from simulation and is never run by ratings.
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
        "metric.hp_loss",
        "target.self",
        "target.ally",
        "target.enemy",
        "target.single",
        "target.blast",
        "target.aoe",
        "trigger.action",
        "trigger.passive",
        "trigger.reaction",
    ];
    let Some(first) = events.first() else {
        return Err("empty trace".into());
    };
    if first.event_type != "battle.started" || first.cycle_value == 0 {
        return Err("trace must start with a positive cycle value".into());
    }
    for (index, event) in events.iter().enumerate() {
        let fail = |message: &str| Err(format!("event {}: {message}", index + 1));
        let id = index as u64 + 1;
        if event.schema_version != 1 || event.event_id != id || event.sequence != id {
            return fail("invalid schema version or sequence");
        }
        if event.battle_id != first.battle_id || event.cycle_value != first.cycle_value {
            return fail("battle identity or cycle value changed");
        }
        if !matches!(
            event.event_type,
            "battle.started"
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
        ) {
            return Err(format!(
                "event {id}: unknown event type {}",
                event.event_type
            ));
        }
        if event.mechanic_id.is_empty() || event.tags.iter().any(|tag| !TAGS.contains(tag)) {
            return fail("empty mechanic or unknown tag");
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
        for ratio in [&event.rotation_value, &event.action_progress]
            .into_iter()
            .flatten()
        {
            let numerator = ratio.numerator.parse::<num_bigint::BigInt>();
            let denominator = ratio.denominator.parse::<num_bigint::BigInt>();
            if numerator.is_err() || denominator.is_err() || denominator.unwrap() <= 0.into() {
                return fail("invalid exact ratio");
            }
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
                    "{{\"remaining\":{},\"unit\":{}}}",
                    d.remaining,
                    json_string(d.unit)
                )
            })
            .unwrap_or_else(|| "null".into());
        format!(concat!(
            "{{\"schema_version\":{},\"battle_id\":{},\"event_id\":{},\"sequence\":{},",
            "\"turn_id\":{},\"cycle_id\":{},\"cycle_number\":{},\"cycle_value\":{},",
            "\"event_type\":{},\"mechanic_id\":{},\"actor_id\":{},\"credit_source_id\":{},\"target_id\":{},",
            "\"tags\":[{}],\"caused_by\":[{}],\"amount\":{{{}}},\"state_change\":{},\"duration\":{},",
            "\"effect_instance_id\":{},\"rotation_value\":{},\"action_progress\":{},",
            "\"damage_type\":{},\"target_shape\":{},\"damage_distribution\":{},\"multiplier_quarters\":{}}}"),
            self.schema_version, json_string(&self.battle_id), self.event_id, self.sequence,
            self.turn_id, self.cycle_id, self.cycle_number, self.cycle_value,
            json_string(self.event_type), json_string(self.mechanic_id), optional_number(self.actor_id),
            optional_number(self.credit_source_id), optional_number(self.target_id), tags, causes, amount,
            change, duration, self.effect_instance_id.map(|n| n.to_string()).unwrap_or_else(|| "null".into()),
            ratio(&self.rotation_value), ratio(&self.action_progress), optional_string(self.damage_type),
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
        let specs = chars.map(|c| c.spec().unwrap());
        let enemies = [Enemy::Bear, Enemy::Tiger];
        let prep = Prepared::against_enemies(&specs, &enemies, 1000)
            .unwrap()
            .with_characters(&[chars[0], chars[1], Character::Generic, Character::Generic])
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
