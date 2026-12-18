"""Conservative paired-trace evidence for enemy Action Delay and Stun credit.

A trace with control removed can diverge in targets and rolls. Only direct enemy
knockouts from an earlier matching enemy action are eligible for credit.
"""
from collections import defaultdict
from fractions import Fraction


def delay_sources(events, enemies):
    return {e["actor_id"] for e in events
            if e["event_type"] == "turn.progress_changed"
            and e["target_id"] in enemies and e["mechanic_id"] == "rune.dark_matter"
            and e["amount"].get("action_delay_percent", 0) > 0}


def _time(event):
    return Fraction(event["elapsed_cycles_exact"])


def _enemy_actions(events, enemies):
    actions = defaultdict(list)
    by_id = {}
    for event in events:
        if event["event_type"] == "action.resolved" and event["actor_id"] in enemies:
            actor = event["actor_id"]
            by_id[event["event_id"]] = (actor, len(actions[actor]), event)
            actions[actor].append(event)
    return actions, by_id


def _stun_skips(events, allies, enemies):
    applications = {e["event_id"]: e["actor_id"] for e in events
                    if e["event_type"] == "status.applied"
                    and e["mechanic_id"] == "status.stun"
                    and e["actor_id"] in allies and e["target_id"] in enemies}
    skips = defaultdict(lambda: defaultdict(list))
    for event in events:
        if event["event_type"] != "status.ticked" or event["mechanic_id"] != "status.stun":
            continue
        source = applications.get(event.get("effect_instance_id"))
        if source is not None and event["target_id"] in enemies:
            skips[source][event["target_id"]].append(_time(event))
    return skips


def stun_sources(events, allies, enemies):
    return set(_stun_skips(events, set(allies), set(enemies)))


def stun_gates(baseline, without_stun, source, allies, enemies):
    """Credit later allied damage only when a skipped enemy action would kill its actor."""
    allies, enemies = set(allies), set(enemies)
    skips = _stun_skips(baseline, allies, enemies).get(source, {})
    return _survival_gates(baseline, without_stun, source, allies, enemies, skips, stun=True)


def delay_gates(baseline, without_delay, source, allies, enemies):
    """Map observed allied actions to a delay source using earlier knockout evidence."""
    allies, enemies = set(allies), set(enemies)
    delays = defaultdict(list)
    for event in baseline:
        if (event["event_type"] == "turn.progress_changed"
                and event["actor_id"] == source and event["target_id"] in enemies
                and event["mechanic_id"] == "rune.dark_matter"):
            delays[event["target_id"]].append(_time(event))
    return _survival_gates(baseline, without_delay, source, allies, enemies, delays)


def _survival_gates(baseline, shadow, source, allies, enemies, controls, *, stun=False):
    original, _ = _enemy_actions(baseline, enemies)
    _, shadow_by_id = _enemy_actions(shadow, enemies)

    intervals = defaultdict(list)
    active = {}
    for event in shadow:
        kind, actor, target = event["event_type"], event["actor_id"], event["target_id"]
        if kind == "health.revive_restore" and target in active:
            start = active.pop(target)
            intervals[target].append((start, _time(event)))
        if kind != "health.damage" or actor not in enemies or target not in allies:
            continue
        change = event.get("state_change") or {}
        if change.get("before", 0) <= 0 or change.get("after") != 0:
            continue
        matches = [shadow_by_id[cause] for cause in event["caused_by"] if cause in shadow_by_id]
        for enemy, ordinal, action in matches:
            if enemy != actor:
                continue
            if stun:
                if _time(action) not in controls.get(enemy, ()):
                    continue
            elif not any(t < _time(action) for t in controls.get(enemy, ())):
                continue
            observed = original[enemy]
            if ordinal < len(observed):
                later = observed[ordinal]
                if _time(later) <= _time(action):
                    continue
                if not stun and later["mechanic_id"] != action["mechanic_id"]:
                    continue
            # The observed enemy may never have taken this action before battle end.
            active.setdefault(target, _time(event))
            break
    for target, start in active.items():
        intervals[target].append((start, None))
    gates = {}
    for event in baseline:
        if event["event_type"] != "action.resolved" or event["actor_id"] not in allies:
            continue
        at = _time(event)
        if any(start < at and (end is None or at < end)
               for start, end in intervals[event["actor_id"]]):
            gates[event["event_id"]] = {source}
    return gates
