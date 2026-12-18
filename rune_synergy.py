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
        rule("basic_damage", character="dps.basic_attack", ability="action.basic_attack"),
        rule("basic_enhancement", ability="action.skill effect.amplification"),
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


def ranked_sets(character, team, limit=5):
    """Shortlist legal full and mixed builds by contextual affinity links."""
    if limit < 1:
        raise ValueError("The shortlist limit must be positive")
    compatible = {name for name in RUNES if rune_compatibility(character, [name] * 4)}
    links = {name: affinity_links(character, team, name) for name in sorted(compatible)}
    names = list(links)
    if not names:
        raise ValueError(f"No compatible Rune affinity for {character}")
    choices = [(name,) * 4 for name in names]
    choices += [(a, a, b, b) for a, b in combinations(names, 2)]

    def rank(sets):
        first, second = sets[0], sets[2]
        # Two half-strength sets each contribute their links. A full set
        # contributes twice. Distinct links break equal-score ties.
        votes = len(links[first]) + len(links[second])
        coverage = len({(name, link) for name in (first, second) for link in links[name]})
        return (-votes, -coverage, sets)

    return tuple(sorted(choices, key=rank)[:limit])


def recommend_sets(character, team):
    """Return the highest-ranked tag recommendation."""
    return ranked_sets(character, team, limit=1)[0]


def recommend_team(team):
    if len(set(team)) != len(team):
        raise ValueError("Team members must be distinct")
    return {name: recommend_sets(name, team) for name in team}


def stat_preferences(character):
    """Prioritize damage scaling or support durability, plus turn frequency."""
    tags = CHARACTERS[character].tags
    preferred = {"speed"}
    if "effect.damage" in tags and "role.dps" in tags:
        preferred.add("attack")
    if "role.support" in tags or "effect.shield" in tags or "effect.vitality" in tags:
        preferred.add("hp")
    return frozenset(preferred)


@lru_cache(maxsize=None)
def stat_layout(stats, preferred, rotation):
    """Build one kit-focused layout using relative gains over base stats."""
    values = dict.fromkeys(STAT_NAMES, 0)
    order = STAT_NAMES[rotation:] + STAT_NAMES[:rotation]
    triples = [(main, *subs) for main in STAT_NAMES
               for subs in combinations((s for s in STAT_NAMES if s != main), 2)]
    layout = []
    for _ in range(4):
        def rank(triple):
            main, a, b = triple
            allocation = {main: 50, a: 25, b: 25}
            off = sum(v for stat, v in allocation.items() if stat not in preferred)
            fallback = "attack" if "attack" not in preferred else "hp"
            secondary = sum(v for stat, v in allocation.items()
                            if stat not in preferred and stat != fallback)
            relative = sum(
                Fraction((values[s] + allocation.get(s, 0)) * BASE_VALUES[s],
                         max(1, getattr(stats, s))) ** 2 for s in preferred)
            tie = (order.index(main), *sorted((order.index(a), order.index(b))))
            return off, secondary, relative, tie

        main, a, b = min(triples, key=rank)
        layout.append((main, (a, b)))
        values[main] += 50
        values[a] += 25
        values[b] += 25
    return tuple(layout)


def synergy_runes(character, sets, seed):
    """Allocate one character-focused layout across the four Rune slots.

    Each Rune has 50 main and 25+25 substat value. Nonpreferred stats
    fill remaining distinct slots. Base stats determine relative gains.
    """
    from rating_report import CHARACTER_FACTORIES
    sets = tuple(sets)
    if len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    preferred = stat_preferences(character)
    stats = CHARACTER_FACTORIES[character]().stats
    layout = stat_layout(stats, preferred, seed % 5)
    return [Rune(set_id, main, subs) for set_id, (main, subs) in zip(sets, layout)]


def stat_shortlist(character, limit=3):
    """Offer distinct kit-focused stat totals for combat comparison."""
    from rating_report import CHARACTER_FACTORIES
    if not 1 <= limit <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    preferred = stat_preferences(character)
    stats = CHARACTER_FACTORIES[character]().stats
    current = stat_layout(stats, preferred, 0)
    primary = "attack" if "attack" in preferred else "hp" if "hp" in preferred else "speed"
    core = ("hp", "attack", "speed")

    def focused(main):
        subs = tuple(s for s in core if s != main)
        return tuple((main, subs) for _ in range(4))

    split = tuple(focused(primary if i % 2 == 0 else "speed")[i] for i in range(4))
    proposals = [("character_focus", current), (primary + "_main", focused(primary)),
                 ("speed_main", focused("speed")), ("split", split)]
    proposals += [(s + "_main", focused(s)) for s in core]
    seen, result = set(), []
    for label, layout in proposals:
        bonuses = dict.fromkeys(STAT_NAMES, 0)
        for main, subs in layout:
            for stat, value in Rune("stat_only", main, subs).bonuses().items():
                bonuses[stat] += value
        signature = tuple(bonuses.values())
        if signature in seen:
            continue
        seen.add(signature)
        result.append((label, layout))
        if len(result) == limit:
            break
    return tuple(result)
