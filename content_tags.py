"""Controlled content tags for roster discovery and team suggestions.

These describe kit capabilities. Battle event tags remain a separate schema.
"""
from dataclasses import dataclass, replace
from itertools import combinations

# Descriptions are also the validation catalog. Add new tags here before use.
CATALOG = {
    "stat.hp": "Maximum HP stat",
    "stat.attack": "Attack stat",
    "stat.physical_defense": "Physical Defense stat",
    "stat.magical_defense": "Magical Defense stat",
    "stat.speed": "Speed stat",
    "stat.critical_chance": "Critical Chance stat",
    "scaling.speed": "Effect magnitude scales with the source’s Speed",
    "scaling.damage_dealt": "Effect magnitude depends on damage dealt",
    "scaling.shield_damage": "Effect magnitude depends on damage absorbed by Shields",
    "scaling.attack": "Ability damage scales with the source's Attack",
    "scaling.physical_defense": "Effect scales with the source's Physical Defense",
    "scaling.magical_defense": "Effect scales with the source's Magical Defense",
    "scaling.max_hp": "Effect magnitude scales with the source's maximum HP",
    "scaling.current_hp": "Effect magnitude scales with the source's current HP",
    "scaling.target_max_hp": "Effect magnitude scales with the target's maximum HP",
    "mechanic.can_crit": "Damage can roll Critical Chance",
    "mechanic.chance_proc": "Ability has a chance-based proc",
    "support.proc_chance": "Increases allied chance-based proc rates",
    "mechanic.turn_frequency": "Speed affects action frequency",
    "role.dps": "Primary or secondary damage dealer",
    "role.sub_dps": "Secondary damage dealer",
    "role.support": "Provides meaningful benefits to allies",
    "role.sustain": "Keeps allies alive through healing or shields",
    "role.tank": "Absorbs pressure or redirects enemy attacks",
    "support.buffer": "Improves allied combat performance",
    "support.action_advance": "Advances another ally's action",
    "support.sp": "Grants or increases shared Skill Points for the party",
    "support.heal": "Restores HP to other allies",
    "support.shield": "Grants Shields to other allies",
    "support.siphon": "Grants Siphon to other allies",
    "support.physical_shred": "Reduces enemy Physical Defense for the party",
    "support.magical_shred": "Reduces enemy Magical Defense for the party",
    "trigger.ally_attack": "Benefits when another ally attacks, subject to ability conditions",
    "action.basic_attack": "Can use a Basic Attack",
    "action.skill": "Can use a Skill",
    "action.special_attack": "Enemy can use a Special Attack",
    "action.skill_attack": "Can deal damage with a Skill",
    "action.skill_ally": "Can use a Skill on another ally",
    "action.ultimate": "Can use an Ultimate",
    "support.vulnerability": "Applies Vulnerability to enemies for the party",

    "support.debuffer": "Weakens enemies or increases damage taken",
    "buff.critical_chance": "Increases the wearer's Critical Chance",
    "buff.critical_damage": "Increases the wearer's Critical Damage",
    "buff.attack": "Increases an ally’s Attack stat",
    "buff.basic_attack": "Amplifies the next Basic Attack",
    "buff.magical_attack": "Amplifies an ally's next Magical attack",
    "dps.basic_attack": "Basic Attacks are a meaningful damage source",
    "dps.skill": "Skills directly deal damage",
    "dps.skill_point": "Spending shared Skill Points increases damage output",
    "dps.ultimate": "Ultimate directly deals damage",
    "dps.follow_up": "Deals triggered or automatic damage",
    "effect.damage": "Deals damage",
    "effect.critical": "Damage was increased by a critical hit",
    "effect.amplification": "Increases damage by an amplification modifier",
    "effect.heal": "Restores HP",
    "effect.drain": "Spends the source's HP",
    "effect.shield": "Grants Shields",
    "effect.vitality": "Changes maximum HP through Vitality",
    "effect.taunt": "Influences enemy targeting",
    "effect.mark": "Applies a Mark",
    "effect.debuff": "Applies a debuff",
    "effect.vulnerability": "Increases damage taken",
    "effect.execute": "Can defeat a target at a threshold",
    "effect.stun": "Can prevent a target's turn",
    "effect.action_advance": "Advances action progress",
    "effect.action_delay": "Delays action progress",
    "effect.dark_matter_immunity": "Temporarily prevents Dark Matter from delaying the entity",
    "effect.speed_boost": "Increases Speed",
    "effect.slow": "Reduces Speed",
    "effect.fortified": "Reduces incoming damage through Fortified",
    "effect.defense_ignore": "Ignores a portion of target Defense",
    "effect.penetration": "Ignores original Defense before Shred for the attacker",
    "effect.physical_penetration": "Penetrates Physical Defense",
    "effect.magical_penetration": "Penetrates Magical Defense",
    "effect.shred": "Reduces a target's Defense",
    "effect.physical_shred": "Reduces Physical Defense",
    "effect.magical_shred": "Reduces Magical Defense",
    "effect.attack_boost": "Increases Attack",
    "effect.bleed": "Applies Bleed damage over time",
    "effect.recoil": "Deals recoil damage to the user",
    "effect.dot": "Deals damage over time",
    "effect.siphon": "Restores HP from damage dealt",
    "effect.reflect": "Returns a portion of incoming attack damage to the attacker",
    "resource.sp": "Changes shared Skill Points",
    "resource.energy": "Changes Ultimate energy or its cost",
    "damage.physical": "Physical damage",
    "damage.magical": "Magical damage",
    "damage.mixed": "Mixed damage",
    "damage.mixed_true": "Half mixed and half true damage",
    "damage.true": "True damage",
    "target.single": "Single target",
    "target.blast": "Blast targeting",
    "target.aoe": "Area targeting",
    "target.ally": "Targets allies",
    "target.enemy": "Targets enemies",
    "target.team": "Affects a team",
    "target.self": "Affects the user of the ability",
    "tier.grunt": "Grunt enemy",
    "tier.elite": "Elite enemy",
    "tier.boss": "Boss enemy",
    "rune.basic_attack": "Rune benefits Basic Attacks",
    "rune.skill": "Rune triggers on Skills",
    "rune.ultimate": "Rune triggers on or modifies Ultimates",
    "rune.ally_target": "Rune triggers when targeting another ally",
}
# Strengths describe capability. Weaknesses describe situations a teammate can
# help with. Stat traits are derived from the current base values below.
for _stat in ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance"):
    CATALOG[f"strength.stat.{_stat}"] = f"Base {_stat.replace('_', ' ')} at least 120% of baseline"
    CATALOG[f"weakness.stat.{_stat}"] = f"Base {_stat.replace('_', ' ')} at most 80% of baseline"

TRAIT_DESCRIPTIONS = {
    "strength.sustain": "Provides healing or Shields",
    "strength.resource": "Provides shared resources",
    "strength.area": "Can damage multiple enemies",
    "strength.single": "Has focused single-target damage",
    "strength.control": "Can alter enemy turns or targeting",
    "strength.debuff": "Makes enemies easier to defeat",
    "strength.follow_up": "Deals triggered damage",
    "strength.support": "Improves allied performance",
    "weakness.sp_demand": "Wants shared Skill Points for its kit",
    "weakness.ally_attacks": "Triggered effects benefit from frequent allied attacks",
    "weakness.sustain": "Benefits from allied healing or Shields",
    "weakness.action_advance": "Benefits from allied Action Advance",
    "weakness.physical_support": "Benefits from Physical Defense reduction",
    "weakness.magical_support": "Benefits from Magical Defense reduction",
    "weakness.basic_support": "Benefits from Basic Attack amplification",
    "weakness.proc_support": "Benefits from increased chance-based procs",
    "weakness.attack_support": "Benefits from allied Attack buffs",
}
CATALOG.update(TRAIT_DESCRIPTIONS)
TAG_SCHEMA_VERSION = 9


def _tags(text):
    tags = frozenset(text.split())
    unknown = tags - CATALOG.keys()
    if unknown:
        raise ValueError(f"Unknown content tags: {sorted(unknown)}")
    return tags


@dataclass(frozen=True)
class ContentProfile:
    kind: str
    id: str
    classification: frozenset[str]
    abilities: tuple[tuple[str, frozenset[str]], ...]
    strengths: frozenset[str] = frozenset()
    weaknesses: frozenset[str] = frozenset()
    stat_traits: tuple[tuple[str, frozenset[str]], ...] = ()

    @property
    def tags(self):
        return self.classification.union(self.strengths, self.weaknesses,
                                         *(tags for _, tags in self.abilities),
                                         *(tags for _, tags in self.stat_traits))


def _profile(kind, key, classification, **abilities):
    return ContentProfile(kind, key, _tags(classification),
                          tuple((name, _tags(tags)) for name, tags in abilities.items()))


CHARACTERS = {
    "shade": _profile("character", "shade", "role.support role.sustain dps.basic_attack dps.follow_up",
        shadow_cast="support.proc_chance stat.critical_chance target.team",
        basic="effect.damage damage.mixed target.aoe effect.action_delay mechanic.chance_proc resource.energy resource.sp action.basic_attack",
        eclipse="effect.heal support.heal target.team target.self resource.energy resource.sp action.skill",
        desolated_prison="trigger.ally_attack effect.damage target.team resource.energy action.ultimate"),
    "aurora": _profile("character", "aurora", "role.support support.buffer support.debuffer",
        cosmic_veil="resource.sp action.skill",
        basic="effect.damage damage.true target.aoe action.basic_attack resource.energy resource.sp",
        radiant_glow="effect.dot damage.true target.aoe effect.debuff action.skill resource.energy",
        prismatic_field="buff.attack effect.attack_boost effect.action_advance trigger.ally_attack target.team action.ultimate resource.energy"),
    "angel": _profile("character", "angel", "role.dps role.support role.sustain dps.basic_attack dps.skill dps.skill_point",
        hydration="effect.heal target.self",
        basic="effect.damage damage.magical target.single effect.debuff effect.slow action.basic_attack resource.energy resource.sp",
        tidal_wave="effect.damage damage.magical target.single target.blast target.aoe action.skill action.skill_attack resource.sp resource.energy",
        monsoon_spring="effect.heal support.heal target.team effect.drain resource.energy action.ultimate"),
    "dawn": _profile("character", "dawn", "role.support support.buffer",
        trust_fund="support.sp target.team resource.sp",
        basic="effect.damage damage.magical target.single resource.energy resource.sp action.basic_attack",
        sponsor="buff.basic_attack effect.amplification target.ally resource.energy resource.sp action.skill action.skill_ally",
        investment="support.action_advance effect.action_advance target.ally resource.energy resource.sp support.sp action.ultimate"),
    "soul": _profile("character", "soul", "role.dps dps.basic_attack dps.skill_point dps.follow_up dps.ultimate",
        follow_up="effect.damage damage.true trigger.ally_attack",
        basic="effect.damage damage.true target.single target.blast target.aoe resource.energy resource.sp action.basic_attack",
        enhance="dps.skill_point effect.amplification target.self resource.sp resource.energy action.skill",
        lethal_slash="effect.damage damage.true target.aoe resource.energy action.ultimate"),
    "dylan": _profile("character", "dylan", "role.dps dps.basic_attack dps.skill dps.skill_point dps.ultimate",
        lethality="effect.mark effect.execute",
        basic="effect.damage damage.physical target.blast resource.energy resource.sp action.basic_attack stat.critical_chance buff.critical_chance target.self",
        first_strike="effect.damage damage.physical target.single resource.sp resource.energy action.skill action.skill_attack",
        ambush="effect.damage damage.physical target.aoe effect.action_advance resource.energy action.ultimate"),
    "luna": _profile("character", "luna", "role.dps role.support support.debuffer dps.basic_attack dps.skill dps.skill_point dps.ultimate dps.follow_up",
        ricochet="effect.mark effect.damage trigger.ally_attack",
        basic="effect.damage damage.mixed target.aoe resource.energy resource.sp action.basic_attack",
        exposed="effect.damage damage.mixed target.aoe target.enemy effect.mark effect.debuff effect.vulnerability support.vulnerability resource.sp resource.energy action.skill action.skill_attack",
        meteor_shower="effect.damage damage.mixed target.aoe resource.energy action.ultimate"),
    "lily": _profile("character", "lily", "role.dps role.sub_dps dps.basic_attack dps.skill dps.skill_point dps.ultimate",
        diminishing_light="effect.penetration effect.magical_penetration damage.magical",
        basic="effect.damage damage.magical target.aoe resource.energy resource.sp action.basic_attack",
        arcane_acid="effect.damage damage.magical target.aoe target.enemy effect.debuff effect.shred effect.magical_shred support.magical_shred resource.sp resource.energy action.skill action.skill_attack",
        primordial_energy="effect.damage damage.magical target.aoe target.team effect.amplification buff.magical_attack resource.energy action.ultimate"),
    "tsunade": _profile("character", "tsunade", "role.dps dps.basic_attack dps.skill dps.skill_point dps.ultimate",
        momentum="effect.action_advance",
        basic="effect.damage damage.physical target.single resource.energy resource.sp effect.stun mechanic.chance_proc action.basic_attack",
        body_slam="effect.damage damage.physical target.blast target.enemy effect.debuff effect.shred effect.physical_shred support.physical_shred mechanic.chance_proc resource.sp resource.energy action.skill action.skill_attack",
        thrash="effect.damage damage.physical target.aoe effect.attack_boost mechanic.chance_proc resource.energy action.ultimate"),
    "logan": _profile("character", "logan", "role.support role.sustain role.tank dps.ultimate",
        blood_pact="effect.siphon support.siphon effect.heal target.team target.self",
        basic="effect.damage damage.magical target.blast resource.energy resource.sp action.basic_attack",
        blood_shield="effect.shield support.shield target.team target.self resource.sp action.skill action.skill_ally",
        blood_thirst="effect.damage damage.magical target.aoe effect.taunt effect.siphon support.siphon mechanic.chance_proc target.team resource.energy action.ultimate"),
}
# Scaling is ability-scoped. Fixed damage, reflected damage and echoes do not
# inherit Attack scaling or roll Critical Chance from their source damage.
CHARACTER_SCALING = {
    "shade": {"basic": "scaling.attack mechanic.can_crit", "eclipse": "scaling.max_hp"},
    "aurora": {"basic": "scaling.attack mechanic.can_crit",
               "radiant_glow": "scaling.target_max_hp"},
    "angel": {"basic": "scaling.attack mechanic.can_crit",
              "tidal_wave": "scaling.attack mechanic.can_crit",
              "hydration": "scaling.max_hp", "monsoon_spring": "scaling.current_hp"},
    "dawn": {"basic": "scaling.attack mechanic.can_crit"},
    "soul": {"basic": "scaling.attack mechanic.can_crit",
             "follow_up": "scaling.attack mechanic.can_crit",
             "lethal_slash": "scaling.attack mechanic.can_crit"},
    "dylan": {"basic": "scaling.attack mechanic.can_crit",
              "first_strike": "scaling.attack mechanic.can_crit",
              "ambush": "scaling.attack mechanic.can_crit"},
    "luna": {"basic": "scaling.attack mechanic.can_crit",
             "exposed": "scaling.attack mechanic.can_crit",
             "meteor_shower": "scaling.attack mechanic.can_crit"},
    "lily": {"basic": "scaling.attack mechanic.can_crit",
             "arcane_acid": "scaling.attack mechanic.can_crit",
             "primordial_energy": "scaling.attack mechanic.can_crit"},
    "tsunade": {"basic": "scaling.attack mechanic.can_crit",
                "body_slam": "scaling.attack mechanic.can_crit",
                "thrash": "scaling.attack mechanic.can_crit"},
    "logan": {"basic": "scaling.attack mechanic.can_crit",
              "blood_shield": "scaling.max_hp",
              "blood_thirst": "scaling.attack mechanic.can_crit"},
}


def _with_ability_tags(profile, additions):
    if set(additions) - set(dict(profile.abilities)):
        raise ValueError(f"Unknown ability in scaling tags: {profile.id}")
    return replace(profile, abilities=tuple(
        (name, tags | _tags(additions.get(name, ""))) for name, tags in profile.abilities))


CHARACTERS = {name: _with_ability_tags(profile, CHARACTER_SCALING[name])
              for name, profile in CHARACTERS.items()}

# Traits are qualitative kit properties. Base-stat traits are computed separately
# against the shared 100-point baselines so balance edits stay synchronized.
CHARACTER_TRAITS = {
    "soul": ("single area follow_up", "sp_demand ally_attacks attack_support basic_support"),
    "dawn": ("resource support", "sustain"),
    "dylan": ("single area", "sp_demand sustain physical_support attack_support"),
    "luna": ("area debuff follow_up", "sp_demand ally_attacks attack_support physical_support magical_support"),
    "logan": ("sustain support control area", "action_advance proc_support"),
    "lily": ("area debuff support", "attack_support"),
    "tsunade": ("control debuff area", "physical_support proc_support attack_support"),
    "angel": ("sustain area control", "attack_support magical_support"),
    "aurora": ("area support debuff", "sp_demand"),
    "shade": ("sustain support follow_up control", "ally_attacks physical_support magical_support"),
}
# Include only providers that can actually help the recipient. Requirements
# are checked on a single ability, including its target scope.
WEAKNESS_RESPONSES = {
    "weakness.sp_demand": (("support.sp",),),
    "weakness.ally_attacks": (("effect.damage", "action.basic_attack"),),
    "weakness.sustain": (("effect.heal", "target.team"), ("support.shield", "target.team"),
                         ("support.siphon", "target.team")),
    "weakness.action_advance": (("support.action_advance", "target.ally"),),
    "weakness.physical_support": (("support.physical_shred",),),
    "weakness.magical_support": (("support.magical_shred",), ("buff.magical_attack", "target.team")),
    "weakness.basic_support": (("buff.basic_attack", "target.ally"),),
    "weakness.proc_support": (("support.proc_chance", "target.team"),),
    "weakness.attack_support": (("buff.attack", "target.team"),),
}

from balance_parameters import CHARACTER_STATS
_STAT_TRAIT_NAMES = ("hp", "attack", "physical_defense", "magical_defense", "speed", "critical_chance")
_STAT_BASELINES = (80, 20, 5, 5, 20, 10)


def _character_traits(name, profile):
    strengths, weaknesses = CHARACTER_TRAITS[name]
    stat_traits = []
    for stat, value, baseline in zip(_STAT_TRAIT_NAMES, CHARACTER_STATS[name], _STAT_BASELINES):
        tags = {STAT_TAG_FOR_TRAIT[stat]}
        if value * 100 >= baseline * 120:
            tags.add(f"strength.stat.{stat}")
        elif value * 100 <= baseline * 80:
            tags.add(f"weakness.stat.{stat}")
        stat_traits.append((stat, frozenset(tags)))
    return replace(profile,
                   strengths=_tags(" ".join(f"strength.{t}" for t in strengths.split())),
                   weaknesses=_tags(" ".join(f"weakness.{t}" for t in weaknesses.split())),
                   stat_traits=tuple(stat_traits))


STAT_TAG_FOR_TRAIT = {name: f"stat.{name}" for name in _STAT_TRAIT_NAMES}
CHARACTERS = {name: _character_traits(name, profile) for name, profile in CHARACTERS.items()}


# Stats are also searchable independently of the abilities they support.
STAT_TAGS = {
    "hp": "stat.hp", "attack": "stat.attack",
    "physical_defense": "stat.physical_defense",
    "magical_defense": "stat.magical_defense", "speed": "stat.speed",
    "critical_chance": "stat.critical_chance",
}
STATS = {name: _profile("stat", name, "", value=tag)
         for name, tag in STAT_TAGS.items()}
STATS["speed"] = _with_ability_tags(STATS["speed"], {"value": "stat.speed mechanic.turn_frequency"})
STATS["critical_chance"] = _with_ability_tags(
    STATS["critical_chance"], {"value": "stat.critical_chance mechanic.can_crit"})


# Enemy Special Attacks use their own action category and do not spend party SP.
ENEMIES = {
    "monkey": _profile("enemy", "monkey", "tier.grunt",
        basic="effect.damage damage.mixed target.single action.basic_attack",
        banana_peel="effect.stun mechanic.chance_proc target.enemy"),
    "goblin": _profile("enemy", "goblin", "tier.grunt",
        basic="effect.damage damage.physical target.single action.basic_attack",
        pursuit="effect.action_advance mechanic.chance_proc target.self"),
    "slime": _profile("enemy", "slime", "tier.grunt",
        basic="effect.damage damage.magical target.single action.basic_attack",
        residue="effect.debuff effect.vulnerability target.enemy"),
    "tiger": _profile("enemy", "tiger", "tier.elite",
        swift="effect.speed_boost stat.speed scaling.speed target.self",
        basic="effect.damage damage.physical target.blast action.basic_attack",
        special="effect.damage damage.physical target.blast action.special_attack effect.attack_boost target.self"),
    "unicorn": _profile("enemy", "unicorn", "tier.elite",
        force_field="effect.fortified target.self",
        basic="effect.damage damage.magical target.blast action.basic_attack",
        special="effect.damage damage.magical target.blast action.special_attack effect.heal scaling.damage_dealt target.self"),
    "bear": _profile("enemy", "bear", "tier.boss",
        sharp_claws="effect.defense_ignore target.self",
        basic="effect.damage damage.physical target.single action.basic_attack",
        special="effect.damage damage.physical target.blast action.special_attack effect.dot effect.bleed damage.true scaling.target_max_hp",
        ultimate="effect.damage damage.physical target.aoe action.ultimate effect.recoil scaling.max_hp target.self"),
}

# Attack scaling and critical eligibility belong to each original attack.
# Bleed and recoil have their own scaling and are not Attack-scaled.
ENEMY_ATTACKS = {
    "monkey": ("basic",), "goblin": ("basic",), "slime": ("basic",),
    "tiger": ("basic", "special"), "unicorn": ("basic", "special"),
    "bear": ("basic", "special", "ultimate"),
}
ENEMY_CRIT_ENABLED = frozenset({"monkey", "goblin", "tiger", "bear"})


def _enemy_attack_tags(name, profile):
    additions = {ability: "scaling.attack" + (" mechanic.can_crit" if name in ENEMY_CRIT_ENABLED else "")
                 for ability in ENEMY_ATTACKS[name]}
    return _with_ability_tags(profile, additions)


ENEMIES = {
    name: replace(_enemy_attack_tags(name, profile),
                  classification=profile.classification | frozenset(STAT_TAGS.values())
                  | {"mechanic.turn_frequency"})
    for name, profile in ENEMIES.items()
}

RUNES = {
    "amplify": _profile("rune", "amplify", "rune.skill",
        amplification="effect.amplification target.self action.basic_attack"),
    "recycle": _profile("rune", "recycle", "rune.skill resource.sp",
        restoration="resource.sp target.team"),
    "aftermath": _profile("rune", "aftermath", "rune.skill",
        echo="effect.damage damage.true scaling.damage_dealt target.enemy"),
    "unity": _profile("rune", "unity", "rune.skill rune.ally_target",
        advance="effect.action_advance target.team"),
    "dark_matter": _profile("rune", "dark_matter", "rune.ultimate",
        delay="effect.action_delay effect.dark_matter_immunity target.team target.enemy"),
    "eternal_sun": _profile("rune", "eternal_sun", "rune.skill resource.energy",
        action_energy="resource.energy target.self"),
    "thorns": _profile("rune", "thorns", "rune.basic_attack",
        shield="effect.shield scaling.max_hp target.self",
        reflect="effect.reflect damage.true scaling.shield_damage target.enemy"),
    "sharpness": _profile("rune", "sharpness", "",
        critical="stat.critical_chance buff.critical_chance buff.critical_damage target.self"),
}

@dataclass(frozen=True)
class RuneActivation:
    trigger: str
    cooldown_turns: int
    minimum_pieces: int = 2
    full_pieces: int = 4


# Set activation metadata describes the Reborn rune triggers.
RUNE_ACTIVATION = {
    "amplify": RuneActivation("skill_used", 1),
    "recycle": RuneActivation("skill_used", 2),
    "aftermath": RuneActivation("skill_attack", 1),
    "unity": RuneActivation("skill_targets_other_ally", 2),
    "dark_matter": RuneActivation("ultimate_used", 0),
    "eternal_sun": RuneActivation("skill_used", 1),
    "thorns": RuneActivation("basic_used", 2),
    "sharpness": RuneActivation("passive", 0),
}


RUNE_TRIGGER_ACTIONS = {
    "basic_hit": "action.basic_attack",
    "basic_used": "action.basic_attack",
    "skill_used": "action.skill",
    "skill_attack": "action.skill_attack",
    "skill_targets_other_ally": "action.skill_ally",
    "ultimate_used": "action.ultimate",
    "passive": None,
}


def rune_compatibility(character, set_ids):
    """List active sets whose trigger the character can supply.

    Compatibility is a capability check, not a prediction of activation frequency.
    """
    if character not in CHARACTERS:
        raise ValueError("Only playable characters can equip Runes")
    profile = CHARACTERS[character]
    active = active_rune_sets(set_ids)
    return {key: strength for key, strength in active.items()
            if (RUNE_TRIGGER_ACTIONS[RUNE_ACTIVATION[key].trigger] is None
                or RUNE_TRIGGER_ACTIONS[RUNE_ACTIVATION[key].trigger] in profile.tags)}


def active_rune_sets(set_ids):
    """Return activated set strengths for a four-slot loadout."""
    from collections import Counter
    counts = Counter(set_ids)
    if sum(counts.values()) > 4 or any(key not in RUNE_ACTIVATION for key in counts):
        raise ValueError("Invalid Rune loadout")
    return {key: (100 if count >= RUNE_ACTIVATION[key].full_pieces else 50)
            for key, count in counts.items() if count >= RUNE_ACTIVATION[key].minimum_pieces}


REGISTRIES = {"character": CHARACTERS, "enemy": ENEMIES, "rune": RUNES, "stat": STATS}


def get_profile(kind, key):
    return REGISTRIES[kind][key]


def find_content(kind, required=()):
    """Return profiles containing every requested tag."""
    required = _tags(" ".join(required))
    return [p for p in REGISTRIES[kind].values() if required <= p.tags]


@dataclass(frozen=True)
class SynergyRule:
    id: str
    provider: str
    recipient: str
    targets: frozenset[str]


# Rules identify potential interactions for each ordered character pair.
# Provider tags must appear on an ability with an eligible target.
SYNERGIES = (
    SynergyRule("proc_chance", "support.proc_chance", "mechanic.chance_proc",
                frozenset({"target.team"})),
    SynergyRule("critical_chance_support", "support.proc_chance", "mechanic.can_crit",
                frozenset({"target.team"})),
    SynergyRule("attack_buff", "buff.attack", "effect.damage",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("physical_shred_mixed_true", "support.physical_shred", "damage.mixed_true",
                frozenset({"target.enemy"})),
    SynergyRule("magical_shred_mixed_true", "support.magical_shred", "damage.mixed_true",
                frozenset({"target.enemy"})),
    SynergyRule("magical_amplification", "buff.magical_attack", "damage.magical",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("basic_amplification", "buff.basic_attack", "action.basic_attack",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("ally_advance", "support.action_advance", "role.dps",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("shared_sp", "support.sp", "dps.skill_point",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("vulnerability", "support.vulnerability", "effect.damage",
                frozenset({"target.enemy"})),
    SynergyRule("ally_siphon", "support.siphon", "effect.damage",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("ally_shield", "support.shield", "role.dps",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("ally_healing", "support.heal", "effect.damage",
                frozenset({"target.ally", "target.team"})),
    SynergyRule("ally_attack_trigger", "effect.damage", "trigger.ally_attack",
                frozenset({"target.single", "target.blast", "target.aoe"})),
    SynergyRule("physical_shred", "support.physical_shred", "damage.physical",
                frozenset({"target.enemy"})),
    SynergyRule("physical_shred_mixed", "support.physical_shred", "damage.mixed",
                frozenset({"target.enemy"})),
    SynergyRule("magical_shred", "support.magical_shred", "damage.magical",
                frozenset({"target.enemy"})),
    SynergyRule("magical_shred_mixed", "support.magical_shred", "damage.mixed",
                frozenset({"target.enemy"})),
)


def validate_rules(rules=None):
    """Reject duplicate or unknown rules and unscoped provider tags."""
    rules = SYNERGIES if rules is None else rules
    ids, pairs = set(), set()
    for rule in rules:
        _tags(" ".join((rule.provider, rule.recipient, *rule.targets)))
        if not rule.id or rule.id in ids or (rule.provider, rule.recipient) in pairs:
            raise ValueError(f"Duplicate or empty synergy rule: {rule.id}")
        attack_trigger = rule.provider == "effect.damage" and rule.recipient == "trigger.ally_attack"
        if (not rule.provider.startswith(("support.", "buff.")) and not attack_trigger) or not rule.targets:
            raise ValueError(f"Invalid provider or targets for {rule.id}")
        ids.add(rule.id)
        pairs.add((rule.provider, rule.recipient))
    return True


def validate_profiles(registries=None, rules=None):
    """Validate registered profiles and ability-scoped synergy providers."""
    rules = SYNERGIES if rules is None else rules
    validate_rules(rules)
    registries = REGISTRIES if registries is None else registries
    if set(CHARACTER_TRAITS) != set(CHARACTER_STATS):
        raise ValueError("Every character requires traits and base stats")
    for need, alternatives in WEAKNESS_RESPONSES.items():
        _tags(" ".join((need, *(tag for group in alternatives for tag in group))))
    for threat, responses in ENEMY_RESPONSES.items():
        _tags(" ".join((threat, *responses)))
    if set(RUNE_ENEMY_RESPONSES) != set(RUNES):
        raise ValueError("Every Rune requires enemy response metadata")
    for responses in RUNE_ENEMY_RESPONSES.values():
        _tags(" ".join(responses))
    if "rune" in registries:
        if set(registries["rune"]) != set(RUNE_ACTIVATION):
            raise ValueError("Every Rune requires activation metadata")
        for key, activation in RUNE_ACTIVATION.items():
            if (activation.trigger not in RUNE_TRIGGER_ACTIONS or activation.cooldown_turns < 0
                    or not 1 <= activation.minimum_pieces <= activation.full_pieces <= 4):
                raise ValueError(f"Invalid Rune activation: {key}")
    for kind, registry in registries.items():
        for key, profile in registry.items():
            if profile.kind != kind or profile.id != key:
                raise ValueError(f"Profile identity mismatch: {kind}/{key}")
            if not profile.abilities or len(dict(profile.abilities)) != len(profile.abilities):
                raise ValueError(f"Missing or duplicate abilities: {kind}/{key}")
            if not profile.tags <= CATALOG.keys():
                raise ValueError(f"Unknown tags: {kind}/{key}")
            if kind != "character":
                continue
            for rule in rules:
                if rule.provider in profile.classification:
                    raise ValueError(f"Provider must be ability-scoped: {key}/{rule.id}")
                for ability, tags in profile.abilities:
                    if rule.provider in tags and not tags & rule.targets:
                        if rule.provider == "effect.damage":
                            continue  # Passive/reaction damage does not supply an active attack.
                        raise ValueError(f"Invalid provider target: {key}/{ability}/{rule.id}")
    return True


# Potential responses to enemy capabilities. A response may mitigate a threat
# without removing it. Empty entries identify threats with no direct response.
ENEMY_RESPONSES = {
    "effect.damage": ("effect.shield", "effect.heal", "effect.siphon", "effect.action_delay"),
    "damage.physical": ("stat.physical_defense", "effect.shield"),
    "damage.magical": ("stat.magical_defense", "effect.shield"),
    "damage.mixed": ("stat.physical_defense", "stat.magical_defense", "effect.shield"),
    "effect.dot": ("effect.shield", "effect.heal"),
    "effect.speed_boost": ("effect.action_delay",),
    "effect.action_advance": ("effect.action_delay",),
    "effect.attack_boost": ("effect.shield", "effect.heal", "effect.action_delay"),
    "target.aoe": ("effect.shield", "effect.heal"),
    "effect.vulnerability": ("effect.shield", "effect.heal"),
    "effect.defense_ignore": ("effect.shield", "effect.heal"),
    "effect.fortified": ("effect.vulnerability",),
    "effect.stun": (),
    "effect.heal": (),
}

# Rune-specific responses require an active, compatible set. These describe
# potential effects, including their conditions, without granting immunity.
RUNE_ENEMY_RESPONSES = {
    "amplify": {},
    "recycle": {},
    "aftermath": {},
    "unity": {},
    "dark_matter": {
        "effect.damage": "Delays future enemy actions when the wearer uses an Ultimate.",
        "effect.speed_boost": "Delays the fast enemy's action progress.",
        "effect.action_advance": "Delays action progress when the enemy is eligible.",
        "effect.attack_boost": "Can delay later attacks while the boost remains active.",
    },
    "eternal_sun": {},
    "thorns": {
        "effect.damage": "Grants a Shield on Basic Attack; reflects absorbed attack damage while shielded.",
        "damage.physical": "Shield absorption can trigger Reflect against an attack.",
        "damage.magical": "Shield absorption can trigger Reflect against an attack.",
        "damage.mixed": "Shield absorption can trigger Reflect against an attack.",
        "effect.dot": "A Shield can absorb Bleed damage; Bleed does not trigger attack Reflect.",
        "effect.vulnerability": "A Shield can absorb amplified damage.",
        "effect.defense_ignore": "Shields can absorb damage that ignores Defense.",
        "target.aoe": "A Shield can absorb an area attack on the wearer.",
    },
    "sharpness": {},
}


def rune_enemy_synergies(rune, enemy):
    """List conditional Rune responses to an enemy's tagged capabilities."""
    return tuple((threat, explanation)
                 for threat, explanation in RUNE_ENEMY_RESPONSES[rune].items()
                 if threat in ENEMIES[enemy].tags)


def encounter_coverage(team, enemies, loadouts=None):
    """Describe potential responses to tagged enemy threats, including active Runes."""
    sources = {name: CHARACTERS[name].tags for name in team}
    active = {}
    if loadouts:
        for name, sets in loadouts.items():
            if name not in sources:
                raise ValueError("Rune wearer must be in the team")
            for key in rune_compatibility(name, sets):
                active[f"{name}:{key}"] = key
    result = []
    for enemy in sorted(set(enemies)):
        tags = ENEMIES[enemy].tags
        for threat, responses in ENEMY_RESPONSES.items():
            if threat in tags:
                allies = {name for name, provided in sources.items()
                          if provided.intersection(responses)}
                allies.update(name for name, rune in active.items()
                              if threat in dict(rune_enemy_synergies(rune, enemy)))
                result.append({"enemy": enemy, "threat": threat, "responses": sorted(allies)})
    return result


def synergy_links(team, profiles=None, rules=None):
    """Return one link per matching directed rule, using the providing ability."""
    profiles = CHARACTERS if profiles is None else profiles
    rules = SYNERGIES if rules is None else rules
    links = []
    for source in team:
        abilities = profiles[source].abilities
        for target in team:
            if source == target:
                continue
            for rule in rules:
                provides = any(rule.provider in tags and bool(tags & rule.targets)
                               and (rule.provider != "effect.damage" or bool(tags & {
                                   "action.basic_attack", "action.skill_attack", "action.ultimate"}))
                               for _, tags in abilities)
                receives = rule.recipient in profiles[target].tags
                if rule.provider == "buff.attack":
                    receives = any("scaling.attack" in tags for _, tags in profiles[target].abilities)
                if rule.provider == "support.proc_chance" and rule.recipient == "mechanic.can_crit":
                    from balance_parameters import CHARACTER_STATS
                    receives = receives and CHARACTER_STATS.get(target, (0, 0, 0, 0, 0, 10))[5] > 0
                if provides and receives:
                    links.append((source, target, rule.provider, rule.recipient))
    return links


def weakness_coverage(team, profiles=None):
    """Return each covered need once per recipient, with all eligible providers."""
    profiles = CHARACTERS if profiles is None else profiles
    coverage = []
    for target in team:
        for need in sorted(profiles[target].weaknesses):
            providers = []
            for source in team:
                if source == target:
                    continue
                if any(set(required) <= tags
                   and not (need == "weakness.magical_support"
                            and "buff.magical_attack" in required
                            and not any("damage.magical" in ability and "scaling.attack" in ability
                                        for _, ability in profiles[target].abilities))
                       for _, tags in profiles[source].abilities
                       for required in WEAKNESS_RESPONSES.get(need, ())):
                    providers.append(source)
            if providers:
                coverage.append((target, need, tuple(sorted(providers))))
    return tuple(coverage)


def formation_rank(row):
    """Rank the whole team by its interaction score."""
    return (-row["score"], row["team"])


_LINK_FAMILIES = {
    "support.proc_chance": "proc", "buff.attack": "attack",
    "buff.basic_attack": "basic", "buff.magical_attack": "magic",
    "support.action_advance": "advance", "support.sp": "sp",
    "support.vulnerability": "vulnerability", "support.siphon": "sustain",
    "support.heal": "sustain",
    "support.shield": "sustain", "support.physical_shred": "physical",
    "support.magical_shred": "magic_shred", "effect.damage": "trigger",
}
_NEED_FAMILIES = {
    "weakness.sp_demand": "sp", "weakness.ally_attacks": "trigger",
    "weakness.sustain": "sustain", "weakness.action_advance": "advance",
    "weakness.physical_support": "physical", "weakness.magical_support": "magic_shred",
    "weakness.basic_support": "basic", "weakness.proc_support": "proc",
    "weakness.attack_support": "attack",
}


def team_interaction_score(team, links, coverage):
    """Count distinct directed interactions, including attack frequency.

    Scores guide shortlisting only. Battle results determine actual performance.
    """
    from balance_parameters import CHARACTER_STATS
    contributions = {}

    def add(target, family, source, value):
        bucket = contributions.setdefault((target, family), {})
        bucket[source] = max(bucket.get(source, 0), value)

    for source, target, provider, recipient in links:
        family = _LINK_FAMILIES.get(provider)
        if family is None:
            continue
        # Chance support can affect both crit and other procs. Keep those
        # distinct when the recipient actually has both.
        if provider == "support.proc_chance" and recipient == "mechanic.can_crit":
            family = "crit"
        value = 100
        if family == "trigger":
            speed = CHARACTER_STATS.get(source, (80, 20, 5, 5, 20, 10))[4]
            value = 50 + max(-10, speed) * 5 // 2
        add(target, family, source, value)
    for target, need, sources in coverage:
        family = _NEED_FAMILIES[need]
        for source in sources:
            # Coverage and a matching direct link describe the same benefit.
            value = 100
            if family == "trigger":
                speed = CHARACTER_STATS.get(source, (80, 20, 5, 5, 20, 10))[4]
                value = 50 + max(-10, speed) * 5 // 2
            # Magic shred and a magic damage buff can both be useful.
            if family == "magic_shred" and any(
                    a == source and b == target and p == "buff.magical_attack"
                    for a, b, p, _ in links):
                continue
            add(target, family, source, value)
    return sum(sum(bucket.values()) for bucket in contributions.values()) - sp_pressure(team)


def sp_pressure(team):
    """Estimate unmet SP demand per cycle under the rating action policy.

    Ordinary skills and basics are equally likely across the three rating
    profiles. Dawn and Shade generate SP, while Soul can spend several on
    Enhance. Opening free casts and ultimate income are not assumed here.
    """
    from balance_parameters import CHARACTER_STATS
    net = 0.0
    for name in team:
        speed = CHARACTER_STATS.get(name, (80, 20, 5, 5, 20, 10))[4]
        turns = (max(-10, speed) + 20) / 40
        if name in ("dawn", "shade"):
            net += turns * 0.5
        elif name == "soul":
            # Affordable Enhance choices in rating_enhances: 1/3/5
            # with weights 40/30/20 when all five points are available.
            net -= turns * (((40 + 3 * 30 + 5 * 20) / 90) - 1) * 0.5
    return round(max(0, -net) * 100)


def _connected(team, links):
    """Every member must be connected by at least one synergy path."""
    if not team:
        return False
    seen = {team[0]}
    while True:
        expanded = seen | {b for a, b, *_ in links if a in seen} | {
            a for a, b, *_ in links if b in seen}
        if expanded == seen:
            return len(seen) == len(team)
        seen = expanded


def suggest_teams(required=(), size=4, candidates=None, *, connected_only=False):
    """Rank distinct teams by declared tag interactions. No battles are run."""
    required = _tags(" ".join(required))
    ids = sorted(CHARACTERS if candidates is None else set(candidates))
    if size < 1 or size > len(ids):
        raise ValueError("Team size must fit the candidate roster")
    if any(key not in CHARACTERS for key in ids):
        raise ValueError("Unknown character in candidate roster")
    results = []
    for team in combinations(ids, size):
        tags = frozenset().union(*(CHARACTERS[key].tags for key in team))
        if not required <= tags:
            continue
        links = synergy_links(team)
        coverage = weakness_coverage(team)
        coverage_links = [(source, target) for target, _, sources in coverage for source in sources]
        if connected_only and not _connected(team, links + coverage_links):
            continue
        results.append({"team": team, "links": links, "weakness_coverage": coverage,
                        "score": team_interaction_score(team, links, coverage)})
    return sorted(results, key=formation_rank)


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=(*REGISTRIES, "teams", "catalog"))
    parser.add_argument("--tag", action="append", default=[], help="Required tag, repeatable")
    parser.add_argument("--size", type=int, default=4)
    parser.add_argument("--connected-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.kind == "catalog":
            result = CATALOG
        elif args.kind == "teams":
            result = suggest_teams(args.tag, args.size, connected_only=args.connected_only)
        else:
            result = [{"id": p.id, "tags": sorted(p.tags),
                       "abilities": {name: sorted(tags) for name, tags in p.abilities},
                       "strengths": sorted(p.strengths), "weaknesses": sorted(p.weaknesses),
                       "stats": {name: sorted(tags) for name, tags in p.stat_traits}}
                      for p in find_content(args.kind, args.tag)]
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

