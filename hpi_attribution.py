"""Attribute recorded enemy HP loss using fixed-event counterfactuals."""

from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from typing import Any, Iterable

from two_tone import defense_factor_for, penetrated_defenses, round_ratio, shredded_defense
from defensive_attribution import SurvivalShadows, defensive_metrics


@lru_cache(maxsize=32768)
def _event_time(stamp: str) -> Fraction:
    """Reuse immutable exact timestamps across independent battle traces."""
    return Fraction(stamp)


def replay_damage(snapshot: dict[str, Any],
                  removed_sources: frozenset[str] = frozenset()) -> int:
    """Replay one target's damage with selected external modifiers removed."""
    if snapshot["kind"] == "fixed_after_defense":
        if "upstream" in snapshot and "echo_percent" in snapshot:
            source_loss = sum(0 if removed_sources.intersection(item["gates"])
                              else replay_damage(item["snapshot"], removed_sources)
                              for item in snapshot["upstream"])
            pool = round_ratio(source_loss * snapshot["echo_percent"], 100)
            base, remainder = divmod(pool, snapshot["echo_target_count"])
            after_defense = base + (snapshot["echo_target_index"] < remainder)
        elif "upstream" in snapshot:
            after_defense = sum(round_ratio(
                0 if removed_sources.intersection(item["gates"])
                else replay_damage(item["snapshot"], removed_sources), 10)
                for item in snapshot["upstream"])
        else:
            after_defense = snapshot["amount"]
    elif snapshot["kind"] == "attack":
        missing_enhance = sum(count for source, count in
                              snapshot.get("enhance_sources", {}).items()
                              if source in removed_sources)
        if "amplification_sources" in snapshot:
            quarters = max(0, snapshot["base_multiplier_quarters"] - 3 * missing_enhance)
            total = round_ratio(snapshot["attack"] * quarters, 4)
            total = round_ratio(total * (100 + snapshot.get("damage_increase_percent", 0)), 100)
            amplification = sum(item["percent"] for item in snapshot["amplification_sources"]
                                if item["source_id"] not in removed_sources
                                and not removed_sources.intersection(item.get("enabled_by", [])))
            total = round_ratio(total * (100 + amplification), 100)
        else:
            # Historical snapshots encoded Sponsor as an additive multiplier.
            bonus = sum(item["percent"] for item in snapshot["sponsor_sources"]
                        if item["source_id"] not in removed_sources
                        and not removed_sources.intersection(item.get("enabled_by", [])))
            quarters = max(0, snapshot["base_multiplier_quarters"] - 3 * missing_enhance)
            quarters += round_ratio(snapshot["sponsor_quarters_per_100"] * bonus, 100)
            total = round_ratio(snapshot["attack"] * quarters, 4)
        count = snapshot["target_count"]
        if snapshot["distribution"] == "distributed" and count > 1:
            base, remainder = divmod(total, count)
            raw = base + (snapshot["target_index"] < remainder)
        else:
            raw = total
        if "defense_base" in snapshot:
            base_defense = snapshot["defense_base"]
            sources = [s for s in snapshot["shred_sources"]
                       if s["source_id"] not in removed_sources
                       and not removed_sources.intersection(s.get("enabled_by", []))]
            physical = shredded_defense(base_defense["physical"], sum(
                s["percent"] for s in sources if s["kind"] in ("both", "physical")))
            magical = shredded_defense(base_defense["magical"], sum(
                s["percent"] for s in sources if s["kind"] in ("both", "magical")))
            physical, magical = penetrated_defenses(
                base_defense["physical"], base_defense["magical"], physical, magical,
                *base_defense.get("penetration_percentages", [0, 0]))
            # Older logs recorded Lily's original magical-only ignore field.
            magical -= round_ratio(
                base_defense["magical"] * base_defense.get("magical_base_ignore_percent", 0), 100)
            factor = defense_factor_for(snapshot["attack"], physical, magical,
                                        base_defense["damage_type"], base_defense["ignore_percent"])
        else:
            stored_factor = snapshot["defense_factor"]
            factor = Fraction(stored_factor["numerator"], stored_factor["denominator"])
        after_defense = round_ratio(raw * factor.numerator, factor.denominator)
    else:
        raise ValueError(f"Unknown HPI replay kind: {snapshot['kind']}")
    vulnerability = sum(item["percent"] for item in snapshot["vulnerability_sources"]
                        if item["source_id"] not in removed_sources
                        and not removed_sources.intersection(item.get("enabled_by", [])))
    final = round_ratio(after_defense * (100 + vulnerability), 100)
    final = round_ratio(final * (100 - snapshot.get("fortified_percent", 0)), 100)
    return min(snapshot["hp_before"], max(0, final - snapshot.get("shield_before", 0)))


def _allocate(amount: int, marginals: dict[str, int]) -> tuple[dict[str, int], int]:
    """Allocate integer credit in stable source order, conserving HP."""
    positive = {key: value for key, value in marginals.items() if value > 0}
    if not positive:
        return {}, amount
    total = sum(positive.values())
    credits = {key: amount * value // total for key, value in positive.items()}
    remainder = amount - sum(credits.values())
    for key in sorted(credits)[:remainder]:
        credits[key] += 1
    return credits, 0


def _snapshot_sources(snapshot: dict[str, Any]) -> set[str]:
    sources = set(snapshot.get("enhance_sources", {}))
    for field in ("sponsor_sources", "amplification_sources", "vulnerability_sources", "shred_sources"):
        for item in snapshot.get(field, []):
            sources.add(item["source_id"])
            sources.update(item.get("enabled_by", []))
    for item in snapshot.get("upstream", []):
        sources.update(item["gates"])
        sources.update(_snapshot_sources(item["snapshot"]))
    return sources


class _Dependencies:
    """Track fixed-path action eligibility with one source removed at a time.

    The observed targets and action sequence stay fixed. A shadow that cannot
    afford an action or reach a turn skips it, and carries the unused resource
    or progress forward. No replacement actions are invented.
    """

    def __init__(self, allies: set[str]):
        self.allies = allies
        self.sp: dict[str, int] = {}
        self.max_sp = 0
        self.max_sp_by_source: dict[str, int] = {}
        self.energy: dict[tuple[str, str], int] = {}
        self.energy_cost: dict[str, int] = {}
        self.spent_enhance: dict[str, dict[str, int]] = {}
        self.rates: dict[str, Fraction] = {}
        self.progress: dict[tuple[str, str], Fraction] = {}
        self.last_time = Fraction(0)
        self.last_stamp = None
        self.turn_ready: dict[tuple[str, str], bool] = {}
        self.turn_gates: dict[str, set[str]] = {}
        self.action_gates: dict[str, set[str]] = {}
        self.effect_gates: dict[str, set[str]] = {}
        self.pending_cost: dict[tuple[str, str], set[str]] = {}
        self.enhance: dict[str, dict[str, int]] = {}
        self.last_action: dict[str, tuple[str, set[str]]] = {}
        self.pending: set[str] = set()

    def observe(self, event: dict[str, Any]) -> None:
        stamp = event.get("elapsed_cycles_exact", "0")
        if stamp != self.last_stamp:
            now = _event_time(stamp)
            # Cycle boundary events can carry earlier timestamps.
            if now > self.last_time:
                delta = now - self.last_time
                for key in self.progress:
                    self.progress[key] += self.rates[key[1]] * delta
                self.last_time = now
            self.last_stamp = stamp
        kind, actor, target = event["event_type"], event["actor_id"], event["target_id"]
        amount = event["amount"]
        if kind == "battle.started":
            grants = amount.get("starting_sp_sources", {})
            self.sp = {uid: amount["skill_points"] - grants.get(uid, 0)
                       for uid in self.allies}
            self.max_sp = amount["maximum_skill_points"]
            self.max_sp_by_source = {uid: self.max_sp - grants.get(uid, 0)
                                     for uid in self.allies}
            self.energy_cost = amount["ultimate_costs"]
            self.energy = {(source, uid): value for source in self.allies
                           for uid, value in amount["starting_energy"].items()
                           if uid in self.allies}
            self.rates = {uid: Fraction(rate) for uid, rate in amount["rotation_values"].items()}
        elif kind == "turn.progress_changed" and actor in self.allies:
            before = Fraction(event["state_change"]["before"])
            after = Fraction(event["state_change"]["after"])
            for source in self.allies:
                if source == target:
                    continue
                key = (source, target)
                if key not in self.progress:
                    self.progress[key] = before
                if source != actor and not any(
                        source in self.action_gates.get(cause, set()) for cause in event["caused_by"]):
                    self.progress[key] += after - before
        elif kind == "turn.started":
            gates = set()
            for (source, unit), progress in self.progress.items():
                if unit == actor:
                    ready = progress >= 1
                    self.turn_ready[source, unit] = ready
                    if not ready:
                        gates.add(source)
            self.turn_gates[actor] = gates
            self.last_action.pop(actor, None)
        elif kind == "turn.ended":
            for key in list(self.progress):
                if key[1] != actor:
                    continue
                ready = self.turn_ready.pop(key, self.progress[key] >= 1)
                if ready:
                    self.progress[key] -= 1
            self.turn_gates.pop(actor, None)
            self.last_action.pop(actor, None)
        elif kind == "resource.changed" and amount.get("resource") == "skill_points":
            change = amount["requested_delta"]
            mechanic = event["mechanic_id"]
            for source in self.allies:
                last = self.last_action.get(actor)
                if source in self.turn_gates.get(actor, set()) or (
                        change > 0 and last and last[0] == mechanic and source in last[1]):
                    continue
                # Sponsor's cost and refund form a single zero-net exchange.
                if source == actor and mechanic == "dawn.sponsor":
                    continue
                if change > 0:
                    if source != actor:
                        self.sp[source] = min(self.max_sp_by_source[source], self.sp[source] + change)
                elif change < 0:
                    if self.sp[source] >= -change:
                        self.sp[source] += change
                    elif source != actor:
                        if mechanic == "soul.enhance":
                            stacks = self.enhance.setdefault(actor, {})
                            stacks[source] = stacks.get(source, 0) + 1
                        else:
                            self.pending_cost.setdefault((actor, mechanic), set()).add(source)
        elif kind == "action.resolved" and actor in self.allies:
            gates = set(self.turn_gates.get(actor, set()))
            gates.update(self.pending_cost.pop((actor, event["mechanic_id"]), set()))
            for cause in event["caused_by"]:
                gates.update(self.action_gates.get(cause, set()))
            self.action_gates[event["event_id"]] = gates
            self.last_action[actor] = (event["mechanic_id"], gates)
        elif kind in ("status.applied", "status.refreshed"):
            gates = set(self.turn_gates.get(actor, set()))
            for cause in event["caused_by"]:
                gates.update(self.action_gates.get(cause, set()))
                gates.update(self.effect_gates.get(cause, set()))
            self.effect_gates[event["event_id"]] = gates
            if event.get("effect_instance_id"):
                self.effect_gates[event["effect_instance_id"]] = gates
        elif (kind == "resource.changed" and amount.get("resource") == "enhance_stacks"
              and amount.get("spent")):
            self.spent_enhance[actor] = self.enhance.pop(actor, {})
        elif (kind == "resource.changed" and amount.get("resource") == "ultimate_energy"
              and target in self.allies):
            change = amount["requested_delta"]
            mechanic = event["mechanic_id"]
            missing = self.spent_enhance.pop(target, {}) if mechanic == "soul.basic_attack" else {}
            for source in self.allies:
                if change > 0 and any(
                        source in self.action_gates.get(cause, set()) for cause in event["caused_by"]):
                    continue
                if source in self.turn_gates.get(target, set()) and actor == target:
                    continue
                last = self.last_action.get(target)
                if (change > 0 and actor == target and last and last[0] == mechanic
                        and source in last[1]):
                    continue
                if change > 0:
                    if actor == source and (target != source or mechanic == "dawn.investment_ultimate.energy"):
                        continue
                    gain = change - 20 * missing.get(source, 0)
                    self.energy[source, target] = min(
                        self.energy_cost[target], self.energy[source, target] + max(0, gain))
                elif change < 0:
                    if self.energy[source, target] >= -change:
                        self.energy[source, target] += change
                    elif source != target:
                        self.pending_cost.setdefault((target, mechanic), set()).add(source)

    def damage_gates(self, event: dict[str, Any]) -> set[str]:
        gates: set[str] = set()
        for cause in event["caused_by"]:
            gates.update(self.action_gates.get(cause, set()))
        return gates


def attribute_hpi(events: Iterable[dict[str, Any]],
                  ally_ids: Iterable[str], enemy_ids: Iterable[str], *,
                  include_records: bool = True,
                  verify_replays: bool = True,
                  delay_action_gates: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """Attribute enemy HP loss using damage and fixed-path eligibility shadows.

    Defensive metrics remain separate from offensive HPI. Support receives
    offensive credit when its effects enable an observed action to occur.
    """
    events = list(events)
    allies, enemies = set(ally_ids), set(enemy_ids)
    direct = {uid: 0 for uid in allies}
    enabled = {uid: 0 for uid in allies}
    unassigned = 0
    removed_total = 0
    records = []
    replays: dict[str, dict[str, Any]] = {}
    dependencies = _Dependencies(allies)
    defense = defensive_metrics(events, allies)
    needs_shadows = any(
        (e["event_type"] in {"shield.granted", "health.drain", "health.heal",
                              "health.max_changed", "health.revive_restore"}
         and e["target_id"] in allies)
        or (e["event_type"] == "action.resolved" and e["amount"].get("taunt_redirect"))
        for e in events)
    starting_hp = next((e["amount"].get("starting_hp") for e in events
                        if e["event_type"] == "battle.started"), None)
    shadows = None
    if needs_shadows:
        if starting_hp and allies.issubset(starting_hp):
            shadows = SurvivalShadows(allies, starting_hp)
        else:
            dependencies.pending.add("missing_defensive_starting_hp")
    for event in events:
        dependencies.observe(event)
        if event["event_type"] == "action.resolved" and delay_action_gates:
            dependencies.action_gates.setdefault(event["event_id"], set()).update(
                delay_action_gates.get(event["event_id"], ()))
        if shadows:
            kind, actor = event["event_type"], event["actor_id"]
            if kind == "turn.started":
                gates = shadows.unavailable(actor)
                dependencies.turn_gates.setdefault(actor, set()).update(gates)
            elif kind == "action.resolved":
                gates = shadows.unavailable(actor, event["amount"].get("hp_cost", 0))
                eid = event["event_id"]
                action_gates = dependencies.action_gates.get(eid, set()) | gates
                dependencies.action_gates[eid] = action_gates
                if actor in allies:
                    dependencies.last_action[actor] = (event["mechanic_id"], action_gates)
                shadows.observe(event, action_gates)
                continue
            shadows.observe(event)
        actor = event["actor_id"]
        if event["target_id"] not in enemies or actor not in allies:
            continue
        if event["event_type"] == "unit.removed" and "effect.execute" in event["tags"]:
            # Execute removes remaining HP outside the ordinary damage event.
            applied = event["state_change"]["before"]
            gates = dependencies.damage_gates(event) - {actor}
            credits, leftover = _allocate(applied, {source: applied for source in gates}) if gates else ({}, 0)
            direct[actor] += 0 if gates else applied
            for source, credit in credits.items():
                enabled[source] += credit
            unassigned += leftover
            removed_total += applied
            if include_records:
                records.append({"event_id": event["event_id"], "actor_id": actor,
                                "applied": applied, "direct": 0 if gates else applied,
                                "enabled": credits, "unassigned": leftover})
            continue
        if event["event_type"] != "health.damage":
            continue
        applied = event["amount"]["applied"]
        snapshot = event["amount"].get("hpi_replay")
        if snapshot is None:
            unassigned += applied
            removed_total += applied
            dependencies.pending.add("missing_damage_snapshot")
            continue
        snapshot = dict(snapshot)
        for field in ("sponsor_sources", "amplification_sources", "vulnerability_sources", "shred_sources"):
            if field == "shred_sources" and field not in snapshot:
                continue
            snapshot[field] = [
                dict(item, enabled_by=sorted(dependencies.effect_gates.get(
                    item["instance_id"], set())))
                for item in snapshot.get(field, [])]
        if event["mechanic_id"] == "soul.basic_attack":
            snapshot["enhance_sources"] = {
                source: count for source, count in dependencies.enhance.get(actor, {}).items()
                if source != actor}
        gates = dependencies.damage_gates(event) - {actor}
        if "source_damage_event_ids" in snapshot:
            snapshot["upstream"] = [replays[uid] for uid in snapshot["source_damage_event_ids"]
                                    if uid in replays]
            if len(snapshot["upstream"]) != len(snapshot["source_damage_event_ids"]):
                dependencies.pending.add("missing_upstream_damage_source")
                snapshot.pop("upstream")
        replayed = replay_damage(snapshot) if verify_replays else applied
        if verify_replays and replayed != applied:
            raise ValueError(f"HPI replay mismatch for {event['event_id']}")
        replays[event["event_id"]] = {"snapshot": snapshot, "gates": sorted(gates)}
        sources = _snapshot_sources(snapshot) & allies - {actor}
        sources.update(gates)

        replay_cache = {frozenset(): replayed}

        def replay_without(removed: frozenset[str]) -> int:
            if removed not in replay_cache:
                replay_cache[removed] = (0 if gates.intersection(removed)
                                         else replay_damage(snapshot, removed))
            return replay_cache[removed]

        # The full replay was already validated above. With no external
        # sources or gates, it is also the baseline.
        baseline = replay_without(frozenset(sources)) if sources or gates else replayed
        baseline = min(applied, baseline)
        extra = applied - baseline
        if extra:
            marginals = {
                source: max(0, applied - replay_without(frozenset({source})))
                for source in sources}
            credits, leftover = _allocate(extra, marginals)
        else:
            credits, leftover = {}, 0
        direct[actor] += baseline
        for source, credit in credits.items():
            enabled[source] += credit
        unassigned += leftover
        removed_total += applied
        if include_records:
            records.append({"event_id": event["event_id"], "actor_id": actor,
                            "applied": applied, "direct": baseline,
                            "enabled": credits, "unassigned": leftover})
    return {"direct_by_actor": direct, "enabled_by_actor": enabled,
            "hpi_by_actor": {uid: direct[uid] + enabled[uid] for uid in sorted(allies)},
            "enemy_hp_removed": removed_total, "unassigned": unassigned,
            "defensive_by_actor": defense,
            "pending_mechanisms": sorted(dependencies.pending), "records": records}
