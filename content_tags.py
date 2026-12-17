"""Controlled content tags for roster discovery and team suggestions.

These describe kit capabilities. Battle event tags remain a separate schema.
"""
from dataclasses import dataclass
from itertools import combinations

# Descriptions are also the validation catalog. Add new tags here before use.
CATALOG = {
    "role.dps": "Primary or secondary damage dealer",
    "role.support": "Provides meaningful benefits to allies",
    "role.sustain": "Keeps allies alive through healing or shields",
    "role.tank": "Absorbs pressure or redirects enemy attacks",
    "support.buffer": "Improves allied combat performance",
    "support.debuffer": "Weakens enemies or increases damage taken",
    "buff.basic_attack": "Amplifies the next Basic Attack",
    "dps.basic_attack": "Basic Attacks are a meaningful damage source",
    "dps.skill": "Skills directly deal damage",
    "dps.skill_point": "Spending shared Skill Points increases damage output",
    "dps.ultimate": "Ultimate directly deals damage",
    "dps.follow_up": "Deals triggered or automatic damage",
    "effect.damage": "Deals damage",
    "effect.amplification": "Increases damage by an amplification modifier",
    "effect.heal": "Restores HP",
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
    "effect.speed_boost": "Increases Speed",
    "effect.fortified": "Reduces incoming damage through Fortified",
    "effect.defense_ignore": "Ignores a portion of target Defense",
    "effect.attack_boost": "Increases Attack",
    "effect.dot": "Deals damage over time",
    "effect.siphon": "Restores HP from damage dealt",
    "resource.sp": "Changes shared Skill Points",
    "resource.energy": "Changes Ultimate energy or its cost",
    "damage.physical": "Physical damage",
    "damage.magical": "Magical damage",
    "damage.mixed": "Mixed damage",
    "damage.true": "True damage",
    "target.single": "Single target",
    "target.blast": "Blast targeting",
    "target.aoe": "Area targeting",
    "target.ally": "Targets allies",
    "target.team": "Affects a team",
    "tier.grunt": "Grunt enemy",
    "tier.elite": "Elite enemy",
    "tier.boss": "Boss enemy",
    "rune.basic_attack": "Rune benefits Basic Attacks",
    "rune.skill": "Rune triggers on Skills",
    "rune.ultimate": "Rune triggers on or modifies Ultimates",
    "rune.ally_target": "Rune triggers when targeting another ally",
}
TAG_SCHEMA_VERSION = 1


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
    "dawn": _profile("character", "dawn", "role.support support.buffer buff.basic_attack",
        trust_fund="resource.sp",
        basic="effect.damage damage.magical target.single resource.energy resource.sp",
        sponsor="buff.basic_attack effect.amplification target.ally resource.energy resource.sp",
        investment="effect.action_advance target.ally resource.energy resource.sp"),
    "soul": _profile("character", "soul", "role.dps dps.basic_attack dps.skill_point dps.follow_up dps.ultimate",
        follow_up="effect.damage damage.true",
        basic="effect.damage damage.true target.single resource.energy resource.sp",
        enhance="dps.skill_point effect.amplification resource.sp resource.energy",
        lethal_slash="effect.damage damage.true target.aoe resource.energy"),
    "dylan": _profile("character", "dylan", "role.dps dps.basic_attack dps.skill dps.skill_point dps.ultimate",
        lethality="effect.mark effect.execute",
        basic="effect.damage damage.physical target.blast resource.energy resource.sp",
        first_strike="effect.damage damage.physical target.single resource.sp resource.energy",
        ambush="effect.damage damage.physical target.aoe effect.action_advance resource.energy"),
    "luna": _profile("character", "luna", "role.dps role.support support.debuffer dps.basic_attack dps.skill dps.skill_point dps.ultimate dps.follow_up",
        ricochet="effect.mark effect.damage",
        basic="effect.damage damage.mixed target.aoe resource.energy resource.sp",
        exposed="effect.damage damage.mixed target.aoe effect.mark effect.debuff effect.vulnerability resource.sp resource.energy",
        meteor_shower="effect.damage damage.mixed target.aoe resource.energy"),
    "logan": _profile("character", "logan", "role.support role.sustain role.tank dps.ultimate",
        blood_pact="effect.siphon effect.heal target.team",
        basic="effect.damage damage.magical target.blast resource.energy resource.sp",
        blood_shield="effect.shield target.team resource.sp",
        blood_thirst="effect.damage damage.magical target.aoe effect.vitality effect.taunt resource.energy"),
}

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
    "amplify": _profile("rune", "amplify", "rune.basic_attack buff.basic_attack",
        amplification="effect.amplification"),
    "recycle": _profile("rune", "recycle", "rune.skill resource.sp",
        restoration="resource.sp"),
    "aftermath": _profile("rune", "aftermath", "rune.skill",
        echo="effect.damage damage.true"),
    "unity": _profile("rune", "unity", "rune.skill rune.ally_target",
        advance="effect.action_advance target.team"),
    "dark_matter": _profile("rune", "dark_matter", "rune.ultimate",
        delay="effect.action_delay target.team"),
    "eternal_sun": _profile("rune", "eternal_sun", "rune.ultimate resource.energy",
        cost_reduction="resource.energy"),
}

REGISTRIES = {"character": CHARACTERS, "enemy": ENEMIES, "rune": RUNES}


def get_profile(kind, key):
    return REGISTRIES[kind][key]


def find_content(kind, required=()):
    """Return profiles containing every requested tag."""
    required = _tags(" ".join(required))
    return [p for p in REGISTRIES[kind].values() if required <= p.tags]


# Directed matches between a provider's capability and a recipient's damage style.
SYNERGIES = (
    ("buff.basic_attack", "dps.basic_attack"),
    ("effect.action_advance", "role.dps"),
    ("effect.vulnerability", "role.dps"),
)


def suggest_teams(required=(), size=4, candidates=None):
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
        links = [(a, b, source, benefit) for a in team for b in team if a != b
                 for source, benefit in SYNERGIES
                 if source in CHARACTERS[a].tags and benefit in CHARACTERS[b].tags]
        results.append({"team": team, "links": links, "score": len(links)})
    return sorted(results, key=lambda row: (-row["score"], row["team"]))


def main():
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=(*REGISTRIES, "teams", "catalog"))
    parser.add_argument("--tag", action="append", default=[], help="Required tag, repeatable")
    parser.add_argument("--size", type=int, default=4)
    args = parser.parse_args()
    try:
        if args.kind == "catalog":
            result = CATALOG
        elif args.kind == "teams":
            result = suggest_teams(args.tag, args.size)
        else:
            result = [{"id": p.id, "tags": sorted(p.tags),
                       "abilities": {name: sorted(tags) for name, tags in p.abilities}}
                      for p in find_content(args.kind, args.tag)]
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
