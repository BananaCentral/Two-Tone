//! Versioned catalog of mechanics emitted by the detailed trace.
use super::{Ability, Character, Shape};

#[derive(Clone, Debug)]
pub struct MechanicDefinition {
    pub id: &'static str,
    pub tags: &'static [&'static str],
    pub event_types: &'static [&'static str],
    pub duration_policy: Option<&'static str>,
    pub ability_type: Option<&'static str>,
    pub target_side: Option<&'static str>,
    pub target_shape: Option<&'static str>,
    pub multiplier_quarters: Option<u32>,
    pub speed_effect_percent: Option<i32>,
    pub action_progress_percent: Option<i32>,
}

fn status_tags(id: &str) -> &'static [&'static str] {
    match id {
        "luna.exposed.1" | "luna.exposed.2" => &["effect.mark"],
        "luna.exposed.vulnerability.1"
        | "luna.exposed.vulnerability.2"
        | "status.vulnerability" => &["effect.debuff"],
        "status.physical_shred" => &["effect.debuff", "effect.shred", "effect.physical_shred"],
        "status.magical_shred" => &["effect.debuff", "effect.shred", "effect.magical_shred"],
        "zero.screening_field" => &["effect.buff"],
        "status.slow" => &["effect.slow"],
        "status.speed_boost" => &["effect.speed_boost"],
        "status.stun" | "logan.taunt" => &["effect.control"],
        "aurora.glow" | "status.bleed" | "status.corrosion" => &["effect.dot"],
        "basic.amplification" | "rune.amplify" | "rune.adaptability" | "lily.magic_amp" => {
            &["effect.amplification"]
        }
        "status.immunity" => &["effect.buff"],
        "shield" => &["effect.shield"],
        _ if id.ends_with(".cooldown") => &["effect.cooldown"],
        _ => &["effect.buff"],
    }
}

fn status_duration(id: &str) -> &'static str {
    match id {
        "shield" => "until_depleted",
        "status.immunity" => "target_turn_end",
        "angel.tidal_field" => "target_turn_end",
        "luna.ricochet"
        | "luna.exposed.1"
        | "luna.exposed.2"
        | "luna.exposed.vulnerability.1"
        | "luna.exposed.vulnerability.2"
        | "status.physical_shred"
        | "status.magical_shred"
        | "status.stun" => "target_turn_start",
        "status.vulnerability"
        | "status.slow"
        | "status.speed_boost" => "target_turn_end",
        "aurora.glow" | "status.bleed" | "angel.hydration" => "target_turn_start",
        "aurora.field" | "logan.siphon" | "logan.taunt" | "lily.magic_amp" | "shade.prism"
        | "tsunade.boost.1" | "tsunade.boost.2" | "tsunade.penetration" => "target_turn_end",
        "soul.enhance_stacks"
        | "autumn.dew"
        | "aurora.veil"
        | "basic.amplification"
        | "luna.meteor"
        | "rune.amplify"
        | "rune.adaptability"
        | "soul.follow_up_charges"
        | "combat.follow_up_charges" => "until_consumed",
        "status.corrosion" => "target_turn_start",
        "status.kinetic" | "status.redirect" => "owner_turn_end",
        "hunter.critical" | "hunter.critical_damage" | "hunter.taunt" | "status.fortified" => "target_turn_end",
        "hunter.empowered" => "until_consumed",
        "hunter.duality.damage" => "target_turn_end",
        "zero.screening_field" => "owner_turn_end",
        "autumn.attack" => "target_turn_end",
        "tiger.attack_boost" => "permanent",
        "rune.dark_matter.immunity" => "owner_turn",
        _ if id.ends_with(".cooldown") => "owner_turn",
        _ => "permanent",
    }
}

const ACTION: &[&str] = &["action.resolved", "health.damage", "effect.resolved"];
const STATUS: &[&str] = &[
    "effect.resolved",
    "status.applied",
    "status.refreshed",
    "status.ticked",
    "status.expired",
    "status.removed",
];
const REACTION: &[&str] = &[
    "unit.knocked_out",
    "action.resolved",
    "health.damage",
    "effect.resolved",
    "status.applied",
    "status.refreshed",
    "status.ticked",
    "status.expired",
];
const EFFECT: &[&str] = &[
    "effect.resolved",
    "health.damage",
    "health.heal",
    "status.applied",
    "status.refreshed",
    "status.expired",
];
const SYSTEM: &[&str] = &[
    "unit.knocked_out",
    "battle.started",
    "battle.finished",
    "cycle.started",
    "cycle.ended",
    "turn.started",
    "turn.ended",
    "turn.progress_changed",
    "turn.speed_changed",
    "action.resolved",
    "health.damage",
    "health.heal",
    "resource.changed",
];

const BASIC: &[&str] = &[
    "soul.basic_attack",
    "dawn.basic_attack",
    "dylan.basic_attack",
    "luna.basic_attack",
    "logan.basic_attack",
    "lily.basic_attack",
    "tsunade.basic_attack",
    "angel.basic_attack",
    "aurora.basic_attack",
    "autumn.basic_attack",
    "hunter.basic_attack",
    "shade.basic_attack",
    "zero.basic_attack",
];
const SKILL: &[&str] = &[
    "soul.enhance",
    "dawn.sponsor",
    "dylan.lethal_strike",
    "luna.exposed",
    "logan.blood_shield",
    "lily.arcane_acid",
    "tsunade.body_slam",
    "angel.pressure_jet",
    "aurora.radiant_glow",
    "autumn.serene_grace",
    "hunter.duality",
    "aurora.hp_attack",
    "shade.eclipse",
    "zero.mesh",
];
const ULTIMATE: &[&str] = &[
    "soul.lethal_slash",
    "dawn.investment_ultimate",
    "dylan.ambush",
    "luna.meteor_shower",
    "logan.blood_thirst",
    "lily.primordial_energy",
    "tsunade.thrash",
    "angel.tidal_wave",
    "aurora.prismatic_field",
    "autumn.rally",
    "hunter.battle_cry",
    "shade.desolated_prism",
    "zero.screening",
];
const STATUSES: &[&str] = &[
    "soul.enhance_stacks",
    "combat.follow_up_charges",
    "angel.hydration",
    "angel.tidal_field",
    "aurora.field",
    "aurora.glow",
    "aurora.veil",
    "hunter.no_guard",
    "hunter.empowered",
    "hunter.duality.damage",
    "hunter.critical",
    "hunter.critical_damage",
    "hunter.taunt",
    "autumn.dew",
    "autumn.attack",
    "basic.amplification",
    "lily.magic_amp",
    "logan.siphon",
    "logan.taunt",
    "luna.exposed.1",
    "luna.exposed.2",
    "luna.exposed.vulnerability.1",
    "luna.exposed.vulnerability.2",
    "luna.meteor",
    "rune.amplify",
    "rune.adaptability",
    "status.kinetic",
    "status.redirect",
    "rune.amplify.cooldown",
    "rune.recycle.cooldown",
    "rune.aftermath.cooldown",
    "rune.unity.cooldown",
    "rune.dark_matter.cooldown",
    "rune.eternal_sun.cooldown",
    "rune.thorns.cooldown",
    "rune.sharpness.cooldown",
    "rune.guiding_light.cooldown",
    "rune.adaptability.cooldown",
    "rune.dark_matter.immunity",
    "shade.prism",
    "soul.follow_up_charges",
    "status.bleed",
    "status.corrosion",
    "zero.screening_field",
    "status.magical_shred",
    "status.physical_shred",
    "status.vulnerability",
    "status.slow",
    "status.speed_boost",
    "status.stun",
    "status.immunity",
    "status.fortified",
    "tiger.attack_boost",
    "tsunade.penetration",
    "tsunade.boost.1",
    "tsunade.boost.2",
    "shield",
];
const REACTIONS: &[&str] = &[
    "luna.ricochet",
    "rune.aftermath",
    "rune.thorns",
    "bear.recoil",
    "bleed",
];
const EFFECTS: &[&str] = &[
    "dylan.lethality",
    "angel.hydration",
    "aurora.radiant_glow",
    "aurora.hp_attack",
    "dawn.investment",
    "dawn.sponsor",
    "lily.magical_shred",
    "luna.ricochet.mark",
    "luna.meteor_shower.charge",
    "rune.cooldown",
    "rune.amplify",
    "rune.recycle",
    "rune.unity.advance_quarters",
    "rune.dark_matter",
    "rune.eternal_sun",
    "rune.guiding_light",
    "rune.adaptability",
    "kinetic.release",
    "redirect.transfer",
    "rune.thorns.shield",
    "soul.follow_up.refill",
    "slime.residue",
    "status.cleanse",
    "zero.filter",
    "tsunade.physical_shred",
];
const SYSTEM_IDS: &[&str] = &[
    "system.combat",
    "combat.action",
    "combat.trigger",
    "attack.resolve",
    "attack.damage",
    "character.turn",
    "enemy.turn",
    "turn.start_effects",
    "turn.end_effects",
    "turn.progress",
    "turn.speed",
    "health.heal",
    "skill_points",
    "ultimate_energy",
    "unit.knockout",
];

/// Look up a registered mechanic. Variable strike parameters are also recorded
/// on each damage event, including the different stages of Tidal Wave.
pub fn mechanic_definition(id: &str) -> Option<MechanicDefinition> {
    let (list, tags, event_types, duration_policy, ability_type, target_side) =
        if matches!(id, "redirect.transfer" | "kinetic.release") {
            return Some(MechanicDefinition {
                id: if id == "redirect.transfer" { "redirect.transfer" } else { "kinetic.release" },
                tags: &[], event_types: REACTION, duration_policy: None, ability_type: None,
                target_side: None, target_shape: None, multiplier_quarters: None,
                speed_effect_percent: None, action_progress_percent: None,
            });
        } else if id == "status.corrosion.tick" {
            return Some(MechanicDefinition {
                id: "status.corrosion.tick", tags: &["effect.dot"], event_types: REACTION, duration_policy: None,
                ability_type: None, target_side: None, target_shape: None,
                multiplier_quarters: None,
                speed_effect_percent: None, action_progress_percent: None,
            });
        } else if BASIC.contains(&id) {
            (
                BASIC,
                &["trigger.action"][..],
                ACTION,
                None,
                Some("basic_attack"),
                Some("enemy"),
            )
        } else if SKILL.contains(&id) {
            let side = if matches!(id, "dawn.sponsor" | "logan.blood_shield" | "shade.eclipse" | "autumn.serene_grace" | "zero.mesh") {
                "ally"
            } else {
                "enemy"
            };
            (
                SKILL,
                &["trigger.action"][..],
                ACTION,
                None,
                Some("skill"),
                Some(side),
            )
        } else if ULTIMATE.contains(&id) {
            let side = if matches!(
                id,
                "dawn.investment_ultimate"
                    | "angel.tidal_wave"
                    | "aurora.prismatic_field"
                    | "shade.desolated_prism"
                    | "autumn.rally"
            ) {
                "ally"
            } else {
                "enemy"
            };
            (
                ULTIMATE,
                &["trigger.action"][..],
                ACTION,
                None,
                Some("ultimate"),
                Some(side),
            )
        } else if STATUSES.contains(&id) {
            (
                STATUSES,
                status_tags(id),
                STATUS,
                Some(status_duration(id)),
                None,
                None,
            )
        } else if REACTIONS.contains(&id) {
            (
                REACTIONS,
                if id == "luna.ricochet" {
                    &[][..]
                } else {
                    &["trigger.reaction"][..]
                },
                REACTION,
                if id == "luna.ricochet" {
                    Some("target_turn_start")
                } else {
                    None
                },
                Some("passive"),
                None,
            )
        } else if EFFECTS.contains(&id) {
            (EFFECTS, &[][..], EFFECT, None, None, None)
        } else if SYSTEM_IDS.contains(&id) {
            (SYSTEM_IDS, &[][..], SYSTEM, None, None, None)
        } else {
            return None;
        };
    let canonical = *list.iter().find(|&&candidate| candidate == id)?;
    let strike = [
        Character::Soul,
        Character::Dawn,
        Character::Dylan,
        Character::Luna,
        Character::Logan,
        Character::Lily,
        Character::Tsunade,
        Character::Angel,
        Character::Aurora,
        Character::Shade,
        Character::Zero,
        Character::Autumn,
        Character::Hunter,
    ]
    .into_iter()
    .find_map(|character| {
        let spec = character.spec()?;
        let ability = if character.action_name("basic") == id {
            spec.basic
        } else if character.action_name("skill") == id {
            spec.skill
        } else if character.action_name("ultimate") == id {
            spec.ultimate
        } else {
            return None;
        };
        match ability {
            Ability::Strike(s) => Some(s),
            _ => None,
        }
    });
    Some(MechanicDefinition {
        id: canonical,
        tags,
        event_types,
        duration_policy,
        ability_type,
        target_side,
        target_shape: strike.map(|s| match s.shape {
            Shape::Single => "single",
            Shape::Blast => "blast",
            Shape::Aoe => "aoe",
        }),
        multiplier_quarters: strike.map(|s| u32::from(s.quarters)),
        speed_effect_percent: None,
        action_progress_percent: match id {
            "rune.unity.advance_quarters" => Some(25),
            // Dark Matter is resolved from the living enemy count at activation.
            "rune.dark_matter" => None,
            _ => None,
        },
    })
}
