"""Fixed-path survival attribution and separate, unnormalized defensive metrics.

A shadow removes one ally's support effects while retaining observed actions and
rolls. A shadow never invents replacement actions or unobserved Taunt rolls.
"""
from __future__ import annotations

from typing import Any

from two_tone import round_ratio


class SurvivalShadows:
    def __init__(self, allies: set[str], starting_hp: dict[str, int]):
        self.allies = allies
        self.hp = {s: {u: starting_hp[u] for u in allies} for s in allies}
        self.maximum = {s: dict(self.hp[s]) for s in allies}
        self.shields = {s: {u: [] for u in allies} for s in allies}
        self.skipped = {s: set() for s in allies}
        self.any_skipped: set[str] = set()
        self.redirected = {s: set() for s in allies}

    def unavailable(self, actor: str, cost: int = 0) -> set[str]:
        if actor not in self.allies:
            return set()
        return {s for s in self.allies if self.hp[s][actor] <= cost}

    def _damage(self, source: str, target: str, incoming: int) -> None:
        if target not in self.allies or self.hp[source][target] <= 0:
            return
        pools = self.shields[source][target]
        for pool in pools:
            used = min(pool[1], incoming)
            pool[1] -= used
            incoming -= used
        self.shields[source][target] = [pool for pool in pools if pool[1] > 0]
        self.hp[source][target] = max(0, self.hp[source][target] - incoming)

    def observe(self, event: dict[str, Any], action_gates: set[str] | None = None) -> None:
        kind, actor, target = event["event_type"], event["actor_id"], event["target_id"]
        amount, change = event["amount"], event.get("state_change") or {}
        eid, causes = event["event_id"], event["caused_by"]
        # Unrelated events can still carry a skipped cause to later events.
        affects_shadow = (kind == "action.resolved" or
                          (target in self.allies and kind in (
                              "shield.granted", "health.damage", "health.drain",
                              "health.revive_restore", "health.heal", "health.max_changed")))
        if not affects_shadow and self.any_skipped.isdisjoint(causes):
            return
        for source in self.allies:
            skipped = self.skipped[source]
            if any(cause in skipped for cause in causes):
                skipped.add(eid)
                self.any_skipped.add(eid)
                continue
            if kind == "action.resolved":
                if action_gates and source in action_gates:
                    skipped.add(eid)
                    self.any_skipped.add(eid)
                    continue
                cost = amount.get("hp_cost", 0)
                if actor in self.allies and self.hp[source][actor] <= cost:
                    skipped.add(eid)
                    self.any_skipped.add(eid)
                    continue
                redirect = amount.get("taunt_redirect")
                if redirect and redirect["source_id"] == source:
                    # The observed normal target is the fallback. Unrolled
                    # later Taunts are not fabricated in this fixed path.
                    self.redirected[source].add(eid)
                    for hit in redirect["alternate_hits"]:
                        self._damage(source, hit["target_id"], hit["incoming"])
            elif kind == "shield.granted" and target in self.allies:
                if actor != source and self.hp[source][target] > 0:
                    self.shields[source][target].append(
                        [event.get("effect_instance_id") or eid, amount["granted"]])
            elif kind == "health.damage" and target in self.allies:
                if any(cause in self.redirected[source] for cause in causes):
                    continue
                incoming = amount.get("final_before_hp_cap")
                if incoming is not None:
                    self._damage(source, target, incoming)
            elif kind == "health.drain" and target in self.allies:
                self.hp[source][target] = max(0, self.hp[source][target] - amount["paid"])
            elif kind == "health.revive_restore" and target in self.allies:
                if self.hp[source][target] <= 0:
                    self.hp[source][target] = min(amount["requested"], self.maximum[source][target])
            elif kind == "health.heal" and target in self.allies:
                if self.hp[source][target] <= 0:
                    continue
                if "source_ids" in amount:
                    remaining = [uid for uid in amount["source_ids"] if uid != source]
                    percent = amount["percent"] * len(remaining) // len(amount["source_ids"])
                    requested = round_ratio(amount["source_hp_lost"] * percent, 100)
                elif actor == source:
                    requested = 0
                else:
                    requested = amount.get("requested", amount.get("applied", 0))
                self.hp[source][target] += min(
                    requested, max(0, self.maximum[source][target] - self.hp[source][target]))
            elif kind == "health.max_changed" and target in self.allies and actor != source:
                old = change["before"]
                new = change["after"]
                maximum = max(1, round_ratio(self.maximum[source][target] * new, old))
                self.hp[source][target] = round_ratio(
                    self.hp[source][target] * maximum, self.maximum[source][target])
                self.maximum[source][target] = maximum


def defensive_metrics(events: list[dict[str, Any]], allies: set[str]) -> dict[str, dict[str, int]]:
    """Report observed defensive HP separately from enemy-HP HPI."""
    result = {uid: {"hp_restored": 0, "shield_absorbed": 0, "shield_granted": 0,
                    "hp_spent": 0, "taunt_redirects": 0, "enemy_turns_stunned": 0,
                    "redirected_hp_lost_by_taunter": 0} for uid in allies}
    redirects: dict[str, str] = {}
    stuns: dict[str, str] = {}
    for event in events:
        kind, actor, amount = event["event_type"], event["actor_id"], event["amount"]
        if (kind == "status.applied" and event["mechanic_id"] == "status.stun"
                and actor in allies and event["target_id"] not in allies):
            stuns[event["event_id"]] = actor
        elif kind == "status.ticked" and event["mechanic_id"] == "status.stun":
            source = stuns.get(event.get("effect_instance_id"))
            if source:
                result[source]["enemy_turns_stunned"] += 1
        elif kind == "health.heal" and actor in allies:
            sources = [uid for uid in amount.get("source_ids", [actor]) if uid in allies]
            if sources:
                base, remainder = divmod(amount.get("applied", 0), len(sources))
                for index, uid in enumerate(sorted(sources)):
                    result[uid]["hp_restored"] += base + (index < remainder)
        elif kind == "shield.granted" and actor in allies:
            result[actor]["shield_granted"] += amount["granted"]
        elif kind == "shield.absorbed" and actor in allies:
            result[actor]["shield_absorbed"] += amount["absorbed"]
        elif kind == "health.drain" and actor in allies:
            result[actor]["hp_spent"] += amount["paid"]
        elif kind == "action.resolved" and amount.get("taunt_redirect"):
            redirect = amount["taunt_redirect"]
            uid = redirect["source_id"]
            if uid in allies:
                redirects[event["event_id"]] = uid
                result[uid]["taunt_redirects"] += 1
        elif kind == "health.damage":
            for cause in event["caused_by"]:
                uid = redirects.get(cause)
                if uid and event["target_id"] == uid:
                    result[uid]["redirected_hp_lost_by_taunter"] += amount.get("applied", 0)
    return result
