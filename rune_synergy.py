"""Deterministic Rune and stat recommendations for complete teams.

Affinity rules describe useful kit interactions. Each matched rule contributes
one vote. Combat results remain the measure of actual performance.
"""
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import combinations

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
    ),
    "recycle": (
        rule("skill_use", ability="action.skill"),
        rule("sp_demand", character="dps.skill_point"),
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
        rule("ultimate_cost", ability="action.ultimate resource.energy"),
    ),
    "thorns": (
        rule("basic_use", ability="action.basic_attack"),
        rule("self_shield", ability="effect.shield target.self"),
        rule("taunt_reflect", ability="effect.taunt"),
        rule("vitality_shield", ability="effect.vitality target.self"),
        rule("self_siphon", ability="effect.siphon target.self"),
        rule("shield_support", teammate="support.shield"),
        rule("durability", character="role.tank"),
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


def ranked_sets(character, team, limit=5, *, separate=False, include_mixed=True):
    """Rank legal builds by affinity, optionally taking `limit` of each kind."""
    if limit < 1:
        raise ValueError("The shortlist limit must be positive")
    compatible = {name for name in RUNES if rune_compatibility(character, [name] * 4)}
    links = {name: affinity_links(character, team, name) for name in sorted(compatible)}
    names = list(links)
    if not names:
        raise ValueError(f"No compatible Rune affinity for {character}")
    choices = [(name,) * 4 for name in names]
    if include_mixed:
        choices += [(a, a, b, b) for a, b in combinations(names, 2)]

    def rank(sets):
        first, second = sets[0], sets[2]
        # Two half-strength sets each contribute their links. A full set
        # contributes twice. Distinct links break equal-score ties.
        votes = len(links[first]) + len(links[second])
        coverage = len({(name, link) for name in (first, second) for link in links[name]})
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

    def rank(build):
        first, second = build[0], build[2]
        votes = sum(len(a) + len(b) for a, b in zip(links[first], links[second]))
        coverage = sum(len({(r, link) for r in (first, second) for link in links[r][i]})
                       for i in range(len(teams)))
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


def stat_preferences(character):
    """Prioritize damage scaling or support durability, plus turn frequency."""
    tags = CHARACTERS[character].tags
    preferred = {"speed"}
    if "effect.damage" in tags and "role.dps" in tags:
        preferred.update(("attack", "critical_chance"))
    if "role.support" in tags or "effect.shield" in tags or "effect.vitality" in tags:
        preferred.add("hp")
    return frozenset(preferred)


@lru_cache(maxsize=None)
def stat_layout(stats, preferred, rotation):
    """Select three equally valued stats per Rune using kit priorities."""
    order = STAT_NAMES[rotation:] + STAT_NAMES[:rotation]
    triples = list(combinations(STAT_NAMES, 3))
    values = dict.fromkeys(STAT_NAMES, 0)
    fallback = "attack" if "attack" not in preferred else "hp"
    layout = []
    for _ in range(4):
        def rank(triple):
            missing = len(preferred - set(triple))
            fallback_missing = int(fallback not in triple)
            relative = sum((Fraction((values[s] + 25) * BASE_VALUES[s]) /
                         max(Fraction(1), Fraction(str(getattr(stats, s))))) ** 2
                           for s in triple if s in preferred)
            return missing, fallback_missing, relative, tuple(sorted(order.index(s) for s in triple))

        triple = min(triples, key=rank)
        layout.append(triple)
        for stat in triple:
            values[stat] += 25
    return tuple(layout)


def synergy_runes(character, sets, seed):
    """Allocate three equal stat bonuses per Rune across four slots."""
    from rating_report import CHARACTER_FACTORIES
    sets = tuple(sets)
    if len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    stats = CHARACTER_FACTORIES[character]().stats
    layout = stat_layout(stats, stat_preferences(character), seed % len(STAT_NAMES))
    return [Rune(set_id, triple) for set_id, triple in zip(sets, layout)]


def stat_shortlist(character, limit=3):
    """Offer distinct kit-focused stat totals for combat comparison."""
    from rating_report import CHARACTER_FACTORIES
    if not 1 <= limit <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    preferred = stat_preferences(character)
    stats = CHARACTER_FACTORIES[character]().stats
    current = stat_layout(stats, preferred, 0)
    core = ("hp", "attack", "speed")
    fallback = "attack" if "attack" not in preferred else "hp"

    def with_defense(defense):
        alternate = tuple(s for s in core if s != fallback) + (defense,)
        return tuple(current[i] if i % 2 == 0 else alternate for i in range(4))

    proposals = [("character_focus", current),
                 ("physical_defense_mix", with_defense("physical_defense")),
                 ("magical_defense_mix", with_defense("magical_defense"))]
    seen, result = set(), []
    for label, layout in proposals:
        bonuses = dict.fromkeys(STAT_NAMES, 0)
        for triple in layout:
            for stat, value in Rune("stat_only", triple).bonuses().items():
                bonuses[stat] += value
        signature = tuple(bonuses.values())
        if signature in seen:
            continue
        seen.add(signature)
        result.append((label, layout))
        if len(result) == limit:
            break
    return tuple(result)
