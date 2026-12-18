# Two-Tone Damage Type Standard

**Status:** Draft v0.3  
**Scope:** Damage types, Physical and Magical Defense, and damage calculation order

## 1. Damage type

Every damaging mechanic declares exactly one `damage_type`:

- `physical`
- `magical`
- `mixed`
- `true`

A `health.damage` event records the same type and receives its corresponding tag: `damage.physical`, `damage.magical`, `damage.mixed`, or `damage.true`. The mechanic’s `damage_type` is authoritative; the event tag is generated from it.

## 2. Defense calculation

Physical and Magical Defense reduce damage by a percentage based on the attacker’s Attack stat. A defense value equal to the attacker’s Attack reduces that damage type by 100%.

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

The mixed formula makes each defense contribute 50% of its value. Positive defense can reduce damage to zero, but never below zero. Negative defense is allowed and increases damage above its calculated amount. If the attacker has 0 Attack, the attack calculates to 0 damage and defense does not create damage from that zero value.

## 3. Vulnerability and HP loss

After Defense, apply the target’s total Vulnerability percentage to damage of every type, including True damage:

```text
final_damage = round_nearest(damage_after_defense *
                             (100 + total_vulnerability_percent) / 100)
hp_lost = min(target_current_hp, final_damage)
```

Vulnerability sources add together under the Value Standard. Defense is resolved before Vulnerability. Then cap HP loss at the target’s current HP and record any excess as Overkill. A target with 5 HP that receives 100 final damage loses 5 HP.

Ricochet uses the HP actually lost by each target as its basis. Since that amount is already after Defense and the HP cap, Ricochet does not reapply Defense to its derived damage. Any Vulnerability on a Ricochet recipient still increases the damage it receives.

Round at each resolved damage stage using the Value Standard: nearest whole number, with an exact `.5` rounding up. Do not store fractional damage.

## 4. Examples

- 20 Attack against 20 Physical Defense gives a 0.0 Physical damage factor: **100% reduction**.
- 20 calculated Physical damage against 4 Physical Defense, from an attacker with 20 Attack, deals **16** before Vulnerability.
- 20 calculated Magical damage against 4 Magical Defense, from an attacker with 20 Attack, deals **16** before Vulnerability.
- 20 calculated Mixed damage against 4 Physical and 4 Magical Defense, from an attacker with 20 Attack, deals **16** before Vulnerability: effective Defense is 4.
- 20 calculated Mixed damage against 20 Physical and 0 Magical Defense, from an attacker with 20 Attack, deals **10** before Vulnerability: effective Defense is 10, a 50% reduction.
- 20 calculated Physical damage against -20 Physical Defense, from an attacker with 20 Attack, deals **40** before Vulnerability: the damage factor is 2.0.
- 20 damage after Defense against a target with 30% Vulnerability becomes **26** before the HP cap, for any damage type including True.

## 5. Scope

This standard defines the interaction with Physical and Magical Defense and Vulnerability. Whether shields or other mitigation can reduce True damage remains for those mechanics to define.

## Shred

Calculate [Penetration](Penetration%20Standard.md) from original Defense alongside [Shred](Shred%20Standard.md), then use the resulting Defense in the damage-type calculation. True damage bypasses Defense.
