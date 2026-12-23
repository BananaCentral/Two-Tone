"""Deterministic Rune and stat recommendations for complete teams.

Affinity rules describe useful kit interactions. Related descriptions are
grouped by mechanical reason. Combat results measure actual performance.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

from balance_parameters import RUNE_TUNING
from content_tags import CHARACTERS, RUNES, rune_compatibility
from runes import BASE_VALUES, Rune, STAT_NAMES


@dataclass(frozen=True)
class Affinity:
    id: str
    character: frozenset[str] = frozenset()
    ability: frozenset[str] = frozenset()
    teammate: frozenset[str] = frozenset()


def rule(id, character="", ability="", teammate=""):
    return Affinity(id, frozenset(character.split()), frozenset(ability.split()),
                    frozenset(teammate.split()))


# Ability conditions must all occur on the same ability. Teammate conditions
# match another member of the selected team.
AFFINITIES = {
    "amplify": (
        rule("skill_use", ability="action.skill"),
        rule("basic_damage", character="dps.basic_attack", ability="action.basic_attack"),
        rule("basic_enhancement", ability="action.skill effect.amplification target.self"),
        rule("basic_support", character="dps.basic_attack", teammate="buff.basic_attack"),
        rule("basic_need", character="weakness.basic_support", ability="action.basic_attack"),
    ),
    "recycle": (
        rule("skill_use", ability="action.skill"),
        rule("sp_demand", character="dps.skill_point"),
        rule("shared_resource_need", character="weakness.sp_demand", ability="action.skill"),
        rule("team_sp_demand", ability="action.skill", teammate="dps.skill_point"),
    ),
    "aftermath": (
        rule("skill_hit", ability="action.skill_attack"),
        rule("area_skill", ability="action.skill_attack target.aoe"),
        rule("skill_damage", character="dps.skill", ability="action.skill_attack"),
    ),
    "unity": (
        rule("ally_skill", ability="action.skill_ally"),
        rule("ally_damage", ability="action.skill_ally", teammate="role.dps"),
    ),
    "dark_matter": (
        rule("ultimate_use", ability="action.ultimate"),
        rule("extend_shred_window", ability="effect.shred"),
        rule("extend_vulnerability_window", ability="effect.vulnerability"),
        rule("combine_control", ability="effect.stun"),
        rule("team_debuff_window", ability="action.ultimate", teammate="support.debuffer"),
    ),
    "eternal_sun": (
        rule("skill_use", ability="action.skill"),
        rule("skill_energy", ability="action.skill resource.energy"),
    ),
    "thorns": (
        rule("sustain_need", character="weakness.sustain", ability="action.basic_attack"),
        rule("basic_use", ability="action.basic_attack"),
        rule("self_shield", ability="effect.shield target.self"),
        rule("taunt_reflect", ability="effect.taunt"),
        rule("vitality_shield", ability="effect.vitality target.self"),
        rule("self_siphon", ability="effect.siphon target.self"),
        rule("shield_support", teammate="support.shield"),
        rule("durability", character="role.tank"),
    ),
    "sharpness": (
        rule("critical_damage", ability="mechanic.can_crit"),
        rule("attack_scaling", ability="mechanic.can_crit scaling.attack"),
        rule("critical_dps", character="role.dps", ability="mechanic.can_crit"),
    ),
}


def affinity_links(character, team, rune):
    profile = CHARACTERS[character]
    links = set()
    for affinity in AFFINITIES[rune]:
        if not affinity.character <= profile.tags:
            continue
        if affinity.ability and not any(affinity.ability <= tags for _, tags in profile.abilities):
            continue
        if affinity.teammate:
            if any(other != character and affinity.teammate <= CHARACTERS[other].tags
                   for other in team):
                links.add((affinity.id, "team"))
        else:
            links.add((affinity.id, character))
    return frozenset(links)


# Several descriptions can refer to the same activation. Keep the
# descriptions for inspection and score each mechanical reason once.
AFFINITY_GROUPS = {
    "amplify": {"skill_use": "trigger", "basic_damage": "basic",
                "basic_enhancement": "basic", "basic_support": "basic", "basic_need": "basic"},
    "recycle": {"skill_use": "trigger", "sp_demand": "resource",
                "shared_resource_need": "resource", "team_sp_demand": "team_resource"},
    "aftermath": {"skill_hit": "trigger", "area_skill": "area",
                  "skill_damage": "trigger"},
    "unity": {"ally_skill": "trigger", "ally_damage": "team"},
    "dark_matter": {"ultimate_use": "trigger", "extend_shred_window": "debuff",
                    "extend_vulnerability_window": "debuff", "combine_control": "control",
                    "team_debuff_window": "team_debuff"},
    "eternal_sun": {"skill_use": "trigger", "skill_energy": "trigger"},
    "thorns": {"sustain_need": "sustain", "basic_use": "trigger",
               "self_shield": "shield", "taunt_reflect": "targeting",
               "vitality_shield": "shield", "self_siphon": "sustain",
               "shield_support": "shield", "durability": "targeting"},
    "sharpness": {"critical_damage": "crit", "attack_scaling": "scaling",
                  "critical_dps": "crit"},
}


def _affinity_groups(rune, links):
    return frozenset(AFFINITY_GROUPS[rune][name] for name, _ in links)


def rune_affinity_score(character, team, rune, strength=100):
    """Score distinct mechanical reasons for a Rune recommendation."""
    return len(_affinity_groups(rune, affinity_links(character, team, rune)))

def ranked_sets(character, team, limit=5, *, separate=False, include_mixed=True):
    """Rank legal builds by affinity, optionally taking `limit` of each kind."""
    if limit < 1:
        raise ValueError("The shortlist limit must be positive")
    compatible = {name for name in RUNES if rune_compatibility(character, [name] * 4)}
    links = {name: affinity_links(character, team, name) for name in sorted(compatible)}
    names = list(links)
    if not names:
        raise ValueError(f"No compatible Rune affinity for {character}")
    scores = {(r, strength): rune_affinity_score(character, team, r, strength)
              for r in names for strength in (50, 100)}
    choices = [(name,) * 4 for name in names]
    if include_mixed:
        choices += [(a, a, b, b) for a, b in combinations(names, 2)]

    def rank(sets):
        first, second = sets[0], sets[2]
        # Two half-strength sets each contribute their links. A full set
        # contributes twice. Distinct links break equal-score ties.
        votes = (2 * scores[first, 100] if first == second else
                 scores[first, 50] + scores[second, 50])
        coverage = sum(len(_affinity_groups(name, links[name])) for name in {first, second})
        return (-votes, -coverage, sets)

    if separate:
        full = sorted((x for x in choices if x[0] == x[2]), key=rank)[:limit]
        mixed = sorted((x for x in choices if x[0] != x[2]), key=rank)[:limit]
        return tuple(sorted(full + mixed, key=rank))
    return tuple(sorted(choices, key=rank)[:limit])


def shared_ranked_sets(character, teams, limit=5, *, include_mixed=True):
    """Shortlist full and mixed builds once across all of a character's teams."""
    if limit < 1:
        raise ValueError("The shortlist limit must be positive")
    teams = tuple(sorted(set(teams)))
    if not teams or any(character not in team for team in teams):
        raise ValueError("Provide at least one team containing the character")
    names = sorted(r for r in RUNES if rune_compatibility(character, [r] * 4))
    if not names:
        raise ValueError(f"No compatible Rune affinity for {character}")
    links = {r: [affinity_links(character, team, r) for team in teams] for r in names}
    scores = {(r, strength): sum(rune_affinity_score(character, team, r, strength)
                                 for team in teams)
              for r in names for strength in (50, 100)}

    def rank(build):
        first, second = build[0], build[2]
        votes = (2 * scores[first, 100] if first == second else
                 scores[first, 50] + scores[second, 50])
        coverage = sum(len(_affinity_groups(r, links[r][i]))
                       for r in {first, second} for i in range(len(teams)))
        return (-votes, -coverage, build)

    full = [(r,) * 4 for r in names]
    mixed = [(a, a, b, b) for a, b in combinations(names, 2)] if include_mixed else []
    return tuple(sorted(sorted(full, key=rank)[:limit] + sorted(mixed, key=rank)[:limit], key=rank))


def recommend_sets(character, team, *, include_mixed=True):
    """Return the highest-ranked tag recommendation."""
    return ranked_sets(character, team, limit=1, include_mixed=include_mixed)[0]


def recommend_team(team, *, include_mixed=True):
    if len(set(team)) != len(team):
        raise ValueError("Team members must be distinct")
    return {name: recommend_sets(name, team, include_mixed=include_mixed) for name in team}


# Stat links describe ability scaling. Universal combat benefits are handled
# separately from ability-specific links.
STAT_SYNERGIES = {
    "hp": frozenset({"scaling.max_hp", "scaling.current_hp"}),
    "attack": frozenset({"scaling.attack"}),
    "physical_defense": frozenset({"scaling.physical_defense"}),
    "magical_defense": frozenset({"scaling.magical_defense"}),
    "speed": frozenset({"mechanic.turn_frequency", "scaling.speed"}),
    "critical_chance": frozenset({"mechanic.can_crit"}),
}

# Requirements refer to a single wearer ability. These are indirect benefits
# where appropriate. Echo and Reflect do not roll a second critical hit.
RUNE_STAT_AFFINITIES = {
    "sharpness": {"attack": "mechanic.can_crit scaling.attack",
                  "critical_chance": "mechanic.can_crit"},
    "amplify": {"attack": "action.basic_attack scaling.attack",
                "critical_chance": "action.basic_attack mechanic.can_crit"},
    "aftermath": {"attack": "action.skill_attack scaling.attack",
                  "critical_chance": "action.skill_attack mechanic.can_crit"},
    "thorns": {"hp": "action.basic_attack"},
    "recycle": {"speed": "action.skill"},
    "unity": {"speed": "action.skill_ally"},
    "dark_matter": {"speed": "action.ultimate"},
    "eternal_sun": {"speed": "action.skill"},
}

# Recipient requirements are checked on the actual directed team link.
TEAM_STAT_AFFINITIES = {
    "buff.attack": ("attack", "scaling.attack"),
    "buff.basic_attack": ("attack", "action.basic_attack scaling.attack"),
    "buff.magical_attack": ("attack", "damage.magical scaling.attack"),
    "support.physical_shred": ("attack", "damage.physical"),
    "support.magical_shred": ("attack", "damage.magical"),
}


def stat_affinities(character):
    """Return ability-scoped stat links; universal benefits are separate."""
    profile = CHARACTERS[character]
    return {stat: tuple(name for name, tags in profile.abilities if tags & required)
            for stat, required in STAT_SYNERGIES.items()}


def enemy_stat_affinities(enemy):
    """Inspect enemy stat scaling without assigning equipment to enemies."""
    from content_tags import ENEMIES
    profile = ENEMIES[enemy]
    return {stat: tuple(name for name, tags in profile.abilities if tags & required)
            for stat, required in STAT_SYNERGIES.items()}


def rune_stat_links(character, rune):
    """Explain allocated stats that support a Rune through the wearer's kit."""
    profile = CHARACTERS[character]
    return tuple((stat, required)
                 for stat, required in RUNE_STAT_AFFINITIES.get(rune.set_id, {}).items()
                 if stat in rune.stats and any(set(required.split()) <= tags
                                               for _, tags in profile.abilities))


def _ability_matches(character, required):
    return any(set(required.split()) <= tags for _, tags in CHARACTERS[character].abilities)


# Universal effects apply even when no character ability scales with the stat.
# Defense links describe incoming damage types. True damage has no Defense link.
UNIVERSAL_STAT_LINKS = {
    "hp": frozenset({"stat.hp"}),
    "attack": frozenset(),
    "physical_defense": frozenset({"damage.physical", "damage.mixed"}),
    "magical_defense": frozenset({"damage.magical", "damage.mixed"}),
    "speed": frozenset({"mechanic.turn_frequency"}),
    "critical_chance": frozenset(),
}


@lru_cache(maxsize=8192)
def allocation_synergies(character, sets=(), team=()):
    """Return the applicable links for each stat, without numeric priorities."""
    from content_tags import synergy_links, active_rune_sets, weakness_coverage
    profile = CHARACTERS[character]
    links = {stat: {("combat", tag) for tag in UNIVERSAL_STAT_LINKS[stat]}
             for stat in STAT_NAMES}
    for stat, abilities in stat_affinities(character).items():
        links[stat].update(("ability", ability) for ability in abilities)
    if sets:
        for rune in active_rune_sets(sets):
            for stat, required in RUNE_STAT_AFFINITIES.get(rune, {}).items():
                if _ability_matches(character, required):
                    links[stat].add(("rune", rune, stat))
    if team:
        if character not in team or len(set(team)) != len(team):
            raise ValueError("Team must contain the wearer and distinct characters")
        for source, target, provider, _ in synergy_links(team):
            if target != character or provider not in TEAM_STAT_AFFINITIES:
                continue
            stat, required = TEAM_STAT_AFFINITIES[provider]
            mixed = (provider in ("support.physical_shred", "support.magical_shred")
                     and _ability_matches(character, "damage.mixed scaling.attack"))
            if _ability_matches(character, required) or mixed:
                links[stat].add(("team", source, provider))
        # A covered need can reinforce an allocation only when the wearer's
        # own abilities or defensive stats benefit from that allocation.
        need_stats = {
            "weakness.sustain": ("hp", "physical_defense", "magical_defense"),
            "weakness.attack_support": ("attack",),
            "weakness.basic_support": ("attack",),
            "weakness.physical_support": ("attack",),
            "weakness.magical_support": ("attack",),
        }
        for target, need, sources in weakness_coverage(team):
            if target != character:
                continue
            for stat in need_stats.get(need, ()):
                if stat == "attack" and not _ability_matches(character, "scaling.attack"):
                    continue
                if need == "weakness.physical_support" and not any(
                        _ability_matches(character, tag) for tag in ("damage.physical", "damage.mixed")):
                    continue
                if need == "weakness.magical_support" and not any(
                        _ability_matches(character, tag) for tag in ("damage.magical", "damage.mixed")):
                    continue
                for source in sources:
                    links[stat].add(("team_need", source, need))
    return tuple((stat, frozenset(links[stat])) for stat in STAT_NAMES)


def character_stat_synergies(character, sets=(), team=()):
    """Inspect base stats, per-Rune gains and matching links for any character."""
    from balance_parameters import CHARACTER_STATS
    base = dict(zip(STAT_NAMES, CHARACTER_STATS[character]))
    links = dict(allocation_synergies(character, sets, team))
    return {stat: {"base": base[stat], "main": BASE_VALUES[stat] * 0.4,
                   "sub": BASE_VALUES[stat] * 0.2,
                   "links": tuple(sorted(links[stat]))}
            for stat in STAT_NAMES}


def validate_allocation_rules():
    """Validate extension points when adding stats, Runes or team effects."""
    from content_tags import CATALOG
    if (set(STAT_SYNERGIES) != set(STAT_NAMES) or set(BASE_VALUES) != set(STAT_NAMES)
            or set(UNIVERSAL_STAT_LINKS) != set(STAT_NAMES)):
        raise ValueError("Every stat requires a baseline and synergy definition")
    for tags in UNIVERSAL_STAT_LINKS.values():
        if not tags <= CATALOG.keys():
            raise ValueError("Unknown universal stat synergy tag")
    if set(RUNE_STAT_AFFINITIES) != set(RUNES):
        raise ValueError("Every Rune requires a stat affinity entry")
    for tags in STAT_SYNERGIES.values():
        if not tags <= CATALOG.keys():
            raise ValueError("Unknown stat synergy tag")
    for rules in RUNE_STAT_AFFINITIES.values():
        for stat, required in rules.items():
            if stat not in STAT_NAMES or not set(required.split()) <= CATALOG.keys():
                raise ValueError("Invalid Rune stat affinity")
    for provider, (stat, required) in TEAM_STAT_AFFINITIES.items():
        if stat not in STAT_NAMES or not {provider, *required.split()} <= CATALOG.keys():
            raise ValueError("Invalid team stat affinity")
    return True


@lru_cache(maxsize=4096)
@lru_cache(maxsize=1)
def _incoming_attacks():
    """Phase 1 basic attack samples for estimating Defense gains."""
    from combat_data import phase1_enemies
    return tuple((unit.basic_damage_type, unit.stats.attack, unit.defense_ignore_percent)
                 for unit in phase1_enemies(("monkey", "goblin", "slime", "tiger", "unicorn", "bear")))


@lru_cache(maxsize=4096)
def _defense_gain(physical, magical, gain, kind):
    from math import log

    def damage(attack, ignore, pdef, mdef, damage_type):
        if damage_type == "physical":
            defense = pdef
        elif damage_type == "magical":
            defense = mdef
        elif damage_type == "mixed":
            defense = (pdef + mdef) / 2
        else:
            return attack
        return max(1, attack - defense * (100 - ignore) / 100)

    pnew = physical + (gain if kind == "physical" else 0)
    mnew = magical + (gain if kind == "magical" else 0)
    samples = _incoming_attacks()
    return sum(log(damage(a, ignore, physical, magical, t) /
                   damage(a, ignore, pnew, mnew, t)) for t, a, ignore in samples) / len(samples)


def _base_aware_layout(base, link_counts, sharpness_strength, excluded=()):
    """Explore relative stat and scaling gains using the wearer's base stats.

    These estimates generate a candidate. Combat scoring still decides its value.
    """
    from math import log1p
    hp, attack, physical, magical, speed, crit = base
    increments = tuple(BASE_VALUES[stat] / 5 for stat in STAT_NAMES)
    sharpness = RUNE_TUNING["sharpness"]
    crit_bonus = sharpness["critical_damage"] * sharpness_strength / 10000
    crit_excess = 1.5 * (1 + crit_bonus) - 1
    old_crit_factor = 1 + min(100, crit) / 100 * crit_excess

    def value(counts):
        gains = [count * step for count, step in zip(counts, increments)]
        # Relative changes describe each stat's own effect. Defense mitigation
        # depends on incoming attacks, so combat results decide its actual value.
        relative = log1p(gains[0] / max(1, hp)) if link_counts[0] else 0
        if link_counts[2]:
            relative += _defense_gain(physical, magical, gains[2], "physical")
        if link_counts[3]:
            relative += _defense_gain(physical, magical, gains[3], "magical")
        if link_counts[4]:
            relative += log1p(gains[4] / max(10, max(-10, speed) + 20))
        if link_counts[1]:
            relative += log1p(gains[1] / max(1, attack))
        if link_counts[5]:
            new_crit_factor = 1 + min(100, crit + gains[5]) / 100 * crit_excess
            relative += log1p((new_crit_factor - old_crit_factor) / old_crit_factor)
        return relative

    def rank(counts):
        return value(counts), counts

    # Each main contributes two 20% units and each sub contributes one.
    # Keep distinct weighted totals while exploring four legal pieces.
    from itertools import combinations
    choices = [(main, *subs) for main in range(len(STAT_NAMES))
               for subs in combinations((i for i in range(len(STAT_NAMES)) if i != main), 3)]
    beam = {(tuple(0 for _ in STAT_NAMES), 0): ()}
    for depth in range(4):
        candidates = {}
        for (totals, mains), layout in beam.items():
            for choice in choices:
                main_bit = 1 << choice[0]
                if mains & main_bit:
                    continue
                updated = list(totals)
                for slot, index in enumerate(choice):
                    updated[index] += 2 if slot == 0 else 1
                key = (tuple(updated), mains | main_bit)
                if depth == 3 and key[0] in excluded:
                    continue
                if key not in candidates:
                    candidates[key] = layout + (choice,)
        beam = dict(sorted(candidates.items(), key=lambda item: rank(item[0][0]), reverse=True)[:24])
    if not beam:
        raise ValueError("No legal rune allocation remains")
    best = max(beam, key=lambda key: rank(key[0]))
    return tuple(tuple(STAT_NAMES[i] for i in choice) for choice in beam[best])


def _rune_linked_layout(sets, links):
    """Allocate each Rune's own matching stats, filling other slots by balance."""
    totals = dict.fromkeys(STAT_NAMES, 0)
    layout = []
    mains = set()
    for rune in sets:
        matching = {stat for stat in STAT_NAMES if ("rune", rune, stat) in links[stat]}
        main = min((s for s in STAT_NAMES if s not in mains),
                   key=lambda s: (s not in matching, totals[s], not bool(links[s]), STAT_NAMES.index(s)))
        mains.add(main)
        chosen = [main]
        chosen.extend(sorted(matching - {main}, key=lambda s: STAT_NAMES.index(s))[:3])
        while len(chosen) < 4:
            available = (stat for stat in STAT_NAMES if stat not in chosen)
            stat = min(available, key=lambda s: (totals[s], not bool(links[s]), STAT_NAMES.index(s)))
            chosen.append(stat)
        for slot, stat in enumerate(chosen):
            totals[stat] += 2 if slot == 0 else 1
        layout.append(tuple(chosen))
    return tuple(layout)


def _layout_totals(layout):
    return tuple(sum((2 if slot == 0 else 1) for rune in layout
                     for slot, selected in enumerate(rune) if selected == stat) for stat in STAT_NAMES)


@lru_cache(maxsize=8192)
def stat_shortlist(character, limit=3, *, sets=(), team=()):
    """Generate legal allocations from matching synergy links.

    Candidates use base stats, matching links and each Rune's matching stats.
    Selection battles determine which candidate wins.
    """
    if not 1 <= limit <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    sets, team = tuple(sets), tuple(team)
    if sets and len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    links = dict(allocation_synergies(character, sets, team))
    # Multiple labels on one effect do not make a stat proportionally better.
    # Links establish eligibility; relative stat gains rank the allocations.
    counts = tuple(bool(links[stat]) for stat in STAT_NAMES)
    from balance_parameters import CHARACTER_STATS
    from content_tags import active_rune_sets
    strengths = active_rune_sets(sets) if sets else {}
    base = CHARACTER_STATS[character]
    first = _base_aware_layout(base, counts, strengths.get("sharpness", 0))
    result = [("base_stat_synergy", first)]
    seen = {_layout_totals(first)}
    if sets:
        focused = _rune_linked_layout(sets, links)
        key = _layout_totals(focused)
        if key not in seen:
            result.append(("rune_synergy", focused))
            seen.add(key)
    # Exclude already selected totals when generating the next candidate.
    while len(result) < limit:
        alternative = _base_aware_layout(base, counts, strengths.get("sharpness", 0), tuple(sorted(seen)))
        result.append(("base_stat_alternative", alternative))
        seen.add(_layout_totals(alternative))
    return tuple(result[:limit])


def synergy_runes(character, sets, seed, *, team=()):
    """Equip the first synergy candidate, fixed across battle seeds."""
    sets = tuple(sets)
    if len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    layout = stat_shortlist(character, 1, sets=sets, team=team)[0][1]
    return [Rune(set_id, triple) for set_id, triple in zip(sets, layout)]

