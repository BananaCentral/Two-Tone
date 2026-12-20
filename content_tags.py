"""Controlled content tags for roster discovery and team suggestions.

These describe kit capabilities. Battle event tags remain a separate schema.
"""
from dataclasses import dataclass
from itertools import combinations

# Descriptions are also the validation catalog. Add new tags here before use.
CATALOG = {
    "stat.hp": "Maximum HP stat",
    "stat.attack": "Attack stat",
    "stat.physical_defense": "Physical Defense stat",
    "stat.magical_defense": "Magical Defense stat",
    "stat.speed": "Speed stat",
    "stat.critical_chance": "Critical Chance stat",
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
    "support.shield": "Grants Shields to other allies",
    "support.siphon": "Grants Siphon to other allies",
    "support.physical_shred": "Reduces enemy Physical Defense for the party",
    "support.magical_shred": "Reduces enemy Magical Defense for the party",
    "trigger.ally_attack": "Benefits when another ally attacks, subject to ability conditions",
    "action.basic_attack": "Can use a Basic Attack",
    "action.skill": "Can use a Skill",
    "action.skill_attack": "Can deal damage with a Skill",
    "action.skill_ally": "Can use a Skill on another ally",
    "action.ultimate": "Can use an Ultimate",
    "support.vulnerability": "Applies Vulnerability to enemies for the party",

    "support.debuffer": "Weakens enemies or increases damage taken",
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
TAG_SCHEMA_VERSION = 6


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

    @property
    def tags(self):
        return self.classification.union(*(tags for _, tags in self.abilities))


def _profile(kind, key, classification, **abilities):
    return ContentProfile(kind, key, _tags(classification),
                          tuple((name, _tags(tags)) for name, tags in abilities.items()))


CHARACTERS = {
    "shade": _profile("character", "shade", "role.support role.sustain dps.basic_attack dps.follow_up",
        shadow_cast="support.proc_chance stat.critical_chance target.team",
        basic="effect.damage damage.mixed target.aoe effect.action_delay mechanic.chance_proc resource.energy resource.sp action.basic_attack",
        eclipse="effect.heal target.team target.self resource.energy resource.sp action.skill",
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
        monsoon_spring="effect.heal target.team effect.drain resource.energy action.ultimate"),
    "dawn": _profile("character", "dawn", "role.support support.buffer",
        trust_fund="support.sp target.team resource.sp",
        basic="effect.damage damage.magical target.single resource.energy resource.sp action.basic_attack",
        sponsor="buff.basic_attack effect.amplification target.ally resource.energy resource.sp action.skill action.skill_ally",
        investment="support.action_advance effect.action_advance target.ally resource.energy resource.sp support.sp action.ultimate"),
    "soul": _profile("character", "soul", "role.dps dps.basic_attack dps.skill_point dps.follow_up dps.ultimate",
        follow_up="effect.damage damage.true trigger.ally_attack",
        basic="effect.damage damage.true target.single resource.energy resource.sp action.basic_attack",
        enhance="dps.skill_point effect.amplification target.self resource.sp resource.energy action.skill",
        lethal_slash="effect.damage damage.true target.aoe resource.energy action.ultimate"),
    "dylan": _profile("character", "dylan", "role.dps dps.basic_attack dps.skill dps.skill_point dps.ultimate",
        lethality="effect.mark effect.execute",
        basic="effect.damage damage.physical target.blast resource.energy resource.sp action.basic_attack stat.critical_chance target.self",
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
    from dataclasses import replace
    if set(additions) - set(dict(profile.abilities)):
        raise ValueError(f"Unknown ability in scaling tags: {profile.id}")
    return replace(profile, abilities=tuple(
        (name, tags | _tags(additions.get(name, ""))) for name, tags in profile.abilities))


CHARACTERS = {name: _with_ability_tags(profile, CHARACTER_SCALING[name])
              for name, profile in CHARACTERS.items()}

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


ENEMIES = {
    "monkey": _profile("enemy", "monkey", "tier.grunt",
        basic="effect.damage damage.mixed target.single", banana_peel="effect.stun"),
    "goblin": _profile("enemy", "goblin", "tier.grunt",
        basic="effect.damage damage.physical target.single", pursuit="effect.action_advance"),
    "slime": _profile("enemy", "slime", "tier.grunt",
        basic="effect.damage damage.magical target.single", residue="effect.debuff effect.vulnerability"),
    "tiger": _profile("enemy", "tiger", "tier.elite",
        swift="effect.speed_boost", basic="effect.damage damage.physical target.blast",
        special="effect.damage damage.physical target.blast effect.attack_boost"),
    "unicorn": _profile("enemy", "unicorn", "tier.elite",
        force_field="effect.fortified", basic="effect.damage damage.magical target.blast",
        special="effect.damage damage.magical target.blast effect.heal"),
    "bear": _profile("enemy", "bear", "tier.boss",
        sharp_claws="effect.defense_ignore", basic="effect.damage damage.physical target.single",
        special="effect.damage damage.physical target.blast effect.dot",
        ultimate="effect.damage damage.physical target.aoe"),
}

RUNES = {
    "amplify": _profile("rune", "amplify", "rune.skill buff.basic_attack",
        amplification="effect.amplification"),
    "recycle": _profile("rune", "recycle", "rune.skill resource.sp",
        restoration="resource.sp"),
    "aftermath": _profile("rune", "aftermath", "rune.skill",
        echo="effect.damage damage.true"),
    "unity": _profile("rune", "unity", "rune.skill rune.ally_target",
        advance="effect.action_advance target.team"),
    "dark_matter": _profile("rune", "dark_matter", "rune.ultimate",
        delay="effect.action_delay effect.dark_matter_immunity target.team"),
    "eternal_sun": _profile("rune", "eternal_sun", "rune.skill rune.ultimate resource.energy",
        cost_reduction="resource.energy", action_energy="resource.energy"),
    "thorns": _profile("rune", "thorns", "rune.basic_attack",
        shield="effect.shield scaling.max_hp", reflect="effect.reflect damage.true"),
    "sharpness": _profile("rune", "sharpness", "",
        critical="stat.critical_chance mechanic.can_crit effect.critical"),
    "armored_assault": _profile("rune", "armored_assault", "",
        damage_scaling="effect.damage scaling.physical_defense scaling.magical_defense scaling.attack stat.physical_defense stat.magical_defense stat.attack"),
}

@dataclass(frozen=True)
class RuneActivation:
    trigger: str
    cooldown_turns: int
    minimum_pieces: int = 2
    full_pieces: int = 4


# Set activation metadata mirrors the combat hooks in rune_combat.py.
RUNE_ACTIVATION = {
    "amplify": RuneActivation("skill_used", 1),
    "recycle": RuneActivation("skill_used", 2),
    "aftermath": RuneActivation("skill_attack", 1),
    "unity": RuneActivation("skill_targets_other_ally", 2),
    "dark_matter": RuneActivation("ultimate_used", 0),
    "eternal_sun": RuneActivation("skill_used", 1),
    "thorns": RuneActivation("basic_used", 2),
    "sharpness": RuneActivation("passive", 0),
    "armored_assault": RuneActivation("passive", 0),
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


# One equal vote per matching rule and ordered character pair.
# Provider tags must appear on an ability with an eligible target.
SYNERGIES = (
    SynergyRule("proc_chance", "support.proc_chance", "mechanic.chance_proc",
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
    for threat, responses in ENEMY_RESPONSES.items():
        _tags(" ".join((threat, *responses)))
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


# Potential responses to observed enemy capabilities. These do not imply immunity.
ENEMY_RESPONSES = {
    "effect.damage": ("effect.shield", "effect.heal", "effect.siphon"),
    "effect.dot": ("effect.shield", "effect.heal"),
    "effect.speed_boost": ("effect.action_delay",),
    "effect.action_advance": ("effect.action_delay",),
    "effect.attack_boost": ("effect.shield", "effect.heal"),
    "target.aoe": ("effect.shield", "effect.heal"),
    "effect.vulnerability": ("effect.shield", "effect.heal"),
    "effect.fortified": ("effect.vulnerability",),
    "effect.stun": (),
    "effect.heal": (),
}


def encounter_coverage(team, enemies, loadouts=None):
    """Describe possible responses to enemy threats, including active Rune sets."""
    sources = {name: CHARACTERS[name].tags for name in team}
    if loadouts:
        for name, sets in loadouts.items():
            if name not in sources:
                raise ValueError("Rune wearer must be in the team")
            for key in rune_compatibility(name, sets):
                sources[f"{name}:{key}"] = RUNES[key].tags
    result = []
    for enemy in sorted(set(enemies)):
        tags = ENEMIES[enemy].tags
        for threat, responses in ENEMY_RESPONSES.items():
            if threat in tags:
                result.append({"enemy": enemy, "threat": threat,
                               "responses": sorted(name for name, provided in sources.items()
                                                   if provided.intersection(responses))})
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
                               for _, tags in abilities)
                if provides and rule.recipient in profiles[target].tags:
                    links.append((source, target, rule.provider, rule.recipient))
    return links


def formation_rank(row):
    """Rank the whole team by equal-count synergy links."""
    return (-row["score"], row["team"])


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
    # A directed pair has the same links in every formation. Keep this cache
    # local so callers can still supply updated catalogs or synergy rules.
    pair_links = {}
    def links_for(team):
        links = []
        for source in team:
            for target in team:
                if source == target:
                    continue
                pair = (source, target)
                if pair not in pair_links:
                    pair_links[pair] = synergy_links(pair)
                links.extend(link for link in pair_links[pair] if link[0] == source)
        return links
    results = []
    for team in combinations(ids, size):
        tags = frozenset().union(*(CHARACTERS[key].tags for key in team))
        if not required <= tags:
            continue
        links = links_for(team)
        if connected_only and not _connected(team, links):
            continue
        results.append({"team": team, "links": links, "score": len(links)})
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
                       "abilities": {name: sorted(tags) for name, tags in p.abilities}}
                      for p in find_content(args.kind, args.tag)]
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

