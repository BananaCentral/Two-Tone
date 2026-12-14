# Two-Tone Damage Type Standard

**Status:** Draft v0.2  
**Scope:** Damage types and their interaction with Physical and Magical Defense

## 1. Damage type

Every damaging mechanic declares exactly one `damage_type`:

- `physical`
- `magical`
- `mixed`
- `true`

A `health.damage` event records the same type and receives its corresponding tag: `damage.physical`, `damage.magical`, `damage.mixed`, or `damage.true`. The mechanic’s `damage_type` is authoritative; the event tag is generated from it.

## 2. Defense calculation

Physical and Magical Defense reduce damage by a percentage based on the attacker’s Attack stat. A defense value equal to the attacker’s Attack reduces that damage type by 100%. Apply mitigation to the calculated damage, then round the resulting HP damage to the nearest whole number using the Value Standard’s rule (`.5` rounds up).

```text
Physical:
damage_factor = max(0, (attacker_attack - target_physical_defense) / attacker_attack)

Magical:
damage_factor = max(0, (attacker_attack - target_magical_defense) / attacker_attack)

Mixed:
effective_defense = (target_physical_defense + target_magical_defense) / 2
damage_factor = max(0, (attacker_attack - effective_defense) / attacker_attack)

damage_after_defense = round_nearest(calculated_damage * damage_factor)

True:
damage_after_defense = calculated_damage
```

The mixed formula makes each defense contribute 50% of its value. Positive defense can reduce damage to zero, but never below zero. Negative defense is allowed and increases damage above its calculated amount. The formula is applied using the exact ratio before rounding HP damage; intermediate percentages are not rounded.

If the attacker has 0 Attack, the attack calculates to 0 damage and defense does not create damage from that zero value.

## 3. Examples

- 20 Attack against 20 Physical Defense gives a 0.0 Physical damage factor: **100% reduction**.
- 20 calculated Physical damage against 4 Physical Defense, from an attacker with 20 Attack, deals **16**.
- 20 calculated Magical damage against 4 Magical Defense, from an attacker with 20 Attack, deals **16**.
- 20 calculated Mixed damage against 4 Physical and 4 Magical Defense, from an attacker with 20 Attack, deals **16**: effective Defense is 4.
- 20 calculated Mixed damage against 20 Physical and 0 Magical Defense, from an attacker with 20 Attack, deals **10**: effective Defense is 10, a 50% reduction.
- 20 calculated Physical damage against -20 Physical Defense, from an attacker with 20 Attack, deals **40**: the damage factor is 2.0.
- True damage is unchanged by Physical or Magical Defense.

Defense changes damage, not Overkill handling. Overkill does not carry over to another target. When negative Defense raises damage above the calculated amount, the event should record that extra as `bonus_damage`; `prevented` remains nonnegative.

## 4. Scope

This standard defines the interaction with Physical and Magical Defense. Whether shields or other mitigation can reduce True damage remains for those mechanics to define.
