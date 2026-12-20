"""Deterministic Rune and stat recommendations for complete teams.

Affinity rules describe useful kit interactions. Each matched rule contributes
one vote. Combat results remain the measure of actual performance.
"""
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import combinations

from balance_parameters import CHARACTER_STATS, RUNE_TUNING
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
    "sharpness": (
        rule("critical_damage", ability="mechanic.can_crit"),
        rule("attack_scaling", ability="mechanic.can_crit scaling.attack"),
        rule("critical_dps", character="role.dps", ability="mechanic.can_crit"),
    ),
    "armored_assault": (
        rule("defense_scaling", ability="scaling.attack"),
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


def rune_affinity_score(character, team, rune, strength=100):
    """Score kit links, accounting for Armored Assault's actual stat conversion."""
    links = affinity_links(character, team, rune)
    if rune != "armored_assault" or not links:
        return len(links)
    _, attack, physical, magical, _, _ = CHARACTER_STATS[character]
    tuning = RUNE_TUNING[rune]
    multiplier = Fraction(tuning["defense_multiplier_halves" if strength == 100
                                 else "two_piece_defense_multiplier_halves"], 2)
    replacement = ((physical + magical) * multiplier
                   + Fraction(attack * tuning["attack_budget_per_point"],
                              tuning["budget_per_damage_point"]))
    # Four Rune slots provide a scale for the relative gain in damage Attack.
    gain = (replacement - attack) / max(1, attack)
    return max(Fraction(0), 1 + 4 * gain)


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
    scores = {(r, strength): sum(rune_affinity_score(character, team, r, strength)
                                 for team in teams)
              for r in names for strength in (50, 100)}

    def rank(build):
        first, second = build[0], build[2]
        votes = (2 * scores[first, 100] if first == second else
                 scores[first, 50] + scores[second, 50])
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


# Stat links describe ability scaling. Universal combat benefits are handled
# separately from ability-specific links.
STAT_SYNERGIES = {
    "hp": frozenset({"scaling.max_hp", "scaling.current_hp"}),
    "attack": frozenset({"scaling.attack"}),
    "physical_defense": frozenset(),
    "magical_defense": frozenset(),
    "speed": frozenset({"mechanic.turn_frequency"}),
    "critical_chance": frozenset({"mechanic.can_crit"}),
}

# Requirements refer to a single wearer ability. These are indirect benefits
# where appropriate. Echo and Reflect do not roll a second critical hit.
RUNE_STAT_AFFINITIES = {
    "armored_assault": {"physical_defense": "scaling.attack",
                        "magical_defense": "scaling.attack", "attack": "scaling.attack"},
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
    "support.vulnerability": ("attack", "scaling.attack"),
    "support.physical_shred": ("attack", "damage.physical"),
    "support.magical_shred": ("attack", "damage.magical"),
    "support.siphon": ("attack", "scaling.attack"),
}


def stat_affinities(character):
    """Return ability-scoped stat links; universal benefits are separate."""
    profile = CHARACTERS[character]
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


@lru_cache(maxsize=8192)
def allocation_scores(character, sets=(), team=()):
    """Return kit, active-Rune and incoming-team stat priorities.

    Scores are heuristic priorities for candidate generation, not win rates.
    Each scaling category counts once, regardless of the number of abilities.
    """
    from content_tags import synergy_links, active_rune_sets
    links = stat_affinities(character)
    kit = dict.fromkeys(STAT_NAMES, 0)
    kit.update(hp=4, speed=4, physical_defense=1, magical_defense=1,
               attack=1, critical_chance=1)
    if links["hp"]:
        kit["hp"] += 3
    if links["attack"]:
        kit["attack"] += 0.6 if sets and "armored_assault" in active_rune_sets(sets) else 3
    if links["critical_chance"]:
        kit["critical_chance"] += 1
    rune_scores = dict.fromkeys(STAT_NAMES, 0)
    if sets:
        for rune, strength in active_rune_sets(sets).items():
            for stat, required in RUNE_STAT_AFFINITIES.get(rune, {}).items():
                if _ability_matches(character, required):
                    weight = 1 if stat == "critical_chance" else 2
                    if rune == "armored_assault" and stat in ("physical_defense", "magical_defense"):
                        weight = 4
                    rune_scores[stat] += weight * strength / 100
    team_scores = dict.fromkeys(STAT_NAMES, 0)
    if team:
        if character not in team or len(set(team)) != len(team):
            raise ValueError("Team must contain the wearer and distinct characters")
        seen = set()
        for source, target, provider, _ in synergy_links(team):
            if target != character or provider not in TEAM_STAT_AFFINITIES:
                continue
            stat, required = TEAM_STAT_AFFINITIES[provider]
            if _ability_matches(character, required) and provider not in seen:
                seen.add(provider)
                team_scores[stat] += 2
                if stat == "attack" and _ability_matches(character, required + " mechanic.can_crit"):
                    team_scores["critical_chance"] += 0.5
    return tuple(kit.items()), tuple(rune_scores.items()), tuple(team_scores.items())


def validate_allocation_rules():
    """Validate extension points when adding stats, Runes or team effects."""
    from content_tags import CATALOG
    if set(STAT_SYNERGIES) != set(STAT_NAMES) or set(BASE_VALUES) != set(STAT_NAMES):
        raise ValueError("Every stat requires a baseline and synergy definition")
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


def stat_preferences(character):
    """Return the three highest kit priorities without a specific loadout."""
    kit = dict(allocation_scores(character)[0])
    return frozenset(sorted(STAT_NAMES, key=lambda s: (-kit[s], STAT_NAMES.index(s)))[:3])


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


def _tag_layout(scores, stats):
    """Use base-stat marginal gains to break close tag-priority ties.

    Defense effectiveness depends on enemy Attack, so both defenses use the
    same neutral tie breaker. Critical Chance adds 1.5x critical damage.
    """
    totals = dict.fromkeys(STAT_NAMES, 0)
    layout = []
    for score in scores:
        def rank(stat):
            base = getattr(stats, stat) + totals[stat]
            if stat == "critical_chance":
                gain = 0.0125 / (1 + 0.005 * base)
            elif stat in ("physical_defense", "magical_defense"):
                gain = 0.2
            else:
                gain = BASE_VALUES[stat] / 4 / max(1, base)
            return (-(score[stat] + min(1, gain) * 0.5), STAT_NAMES.index(stat))
        chosen = sorted(sorted(STAT_NAMES, key=rank)[:3], key=STAT_NAMES.index)
        layout.append(tuple(chosen))
        for stat in chosen:
            totals[stat] += BASE_VALUES[stat] / 4
    return tuple(layout)


def stat_shortlist(character, limit=3, *, sets=(), team=()):
    """Generate up to three distinct, tag-driven allocations for a loadout.

    The same stat budget applies to every wearer. Selection battles choose
    among these candidates; the priorities make no claim of optimality.
    """
    return _stat_shortlist(character, limit, tuple(sets), tuple(team))


@lru_cache(maxsize=32768)
def _stat_shortlist(character, limit, sets, team):
    """Cache immutable allocations shared by planning and battle setup."""
    from collections import Counter
    if not 1 <= limit <= 3:
        raise ValueError("Stat shortlist limit must be between 1 and 3")
    from rating_report import CHARACTER_FACTORIES
    stats = CHARACTER_FACTORIES[character]().stats
    if sets and len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    kit, rune, team_scores = map(dict, allocation_scores(character, sets, team))
    counts = Counter(sets)
    # Set effects matter only on active two- or four-piece sets. Scale the
    # shared bonus to the piece's strength and its actual set interaction.
    per_piece = []
    for set_id in sets or ("",) * 4:
        local = dict.fromkeys(STAT_NAMES, 0)
        strength = (100 if counts[set_id] >= 4 else 50) if counts[set_id] >= 2 else 0
        for stat, required in RUNE_STAT_AFFINITIES.get(set_id, {}).items():
            if strength and _ability_matches(character, required):
                weight = 1 if stat == "critical_chance" else 2
                if set_id == "armored_assault" and stat in ("physical_defense", "magical_defense"):
                    weight = 4
                local[stat] += weight * strength / 100
        per_piece.append(local)
    policies = (("armored_defenses",) if counts["armored_assault"] >= 2 else ()) + (
        "synergy", "balanced", "critical", "survival", "offense", "physical", "magical")
    result, seen = [], set()
    for policy in policies:
        scores = []
        for local in per_piece:
            score = {s: kit[s] + local[s] + team_scores[s] for s in STAT_NAMES}
            if policy == "balanced":
                for s in ("hp", "attack", "speed"):
                    score[s] += 12
            elif policy == "survival":
                for s in ("hp", "physical_defense", "magical_defense"):
                    score[s] += 5 if s == "hp" else 3
            elif policy == "critical":
                if not stat_affinities(character)["critical_chance"]:
                    continue
                score["critical_chance"] += 6
            elif policy == "offense":
                score["attack"] += 6
                if stat_affinities(character)["critical_chance"]:
                    score["critical_chance"] += 3
            elif policy in ("physical", "magical"):
                score[policy + "_defense"] += 7
            scores.append(score)
        if len(scores) != 4:
            continue
        layout = _tag_layout(scores, stats)
        if policy == "armored_defenses":
            defenses = {"physical_defense", "magical_defense"}
            focused = []
            for score in scores:
                third = max((s for s in STAT_NAMES if s not in defenses),
                            key=lambda s: (score[s], -STAT_NAMES.index(s)))
                focused.append(tuple(s for s in STAT_NAMES if s in defenses or s == third))
            layout = tuple(focused)
        # Equipped stats are summed across pieces. Equal totals give the
        # same combat stats even when the individual pieces differ.
        key = tuple(sum(stat in triple for triple in layout) for stat in STAT_NAMES)
        if key not in seen:
            seen.add(key)
            result.append((policy, layout))
        if len(result) == limit:
            break
    return tuple(result)


def synergy_runes(character, sets, seed, *, team=()):
    """Equip the top tag candidate, fixed across battle seeds for fair comparisons."""
    sets = tuple(sets)
    if len(sets) != 4:
        raise ValueError("A benchmark loadout requires four Runes")
    layout = stat_shortlist(character, 1, sets=sets, team=team)[0][1]
    return [Rune(set_id, triple) for set_id, triple in zip(sets, layout)]

