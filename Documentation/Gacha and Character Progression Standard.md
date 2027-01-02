# Two-Tone Gacha and Character Progression Standard

**Status:** Design standard, implementation pending
**Scope:** Character and premium weapon acquisition, duplicate investment, patch budgets, and older-character reviews

## 1. Design goals

All characters share the same design standing. Mythic is an acquisition tier and does not distinguish a limited class of characters. A rotating banner gives players a choice of targets. Characters remain obtainable outside their featured rotation.

## 2. Character banner

- There is one rotating banner system, with five featured characters per rotation.
- Players select one featured character and may change that selection freely.
- Each pull costs 100 coins.
- On a Mythic drop, the selected character has a 75% chance. The remaining 25% awards a random character outside the current rotation.
- Losing the 75/25 guarantees that the next Mythic is the currently selected character.
- Mythic pity and the guarantee carry across rotations and selection changes. A Mythic resets the pity counter. A guaranteed selection or a 75/25 win clears the guarantee.
- Every 10 pulls guarantees an Epic or higher drop. The exact interaction with higher rarities and the Epic counter remains open.

| Character pity counter | Mythic chance |
|---|---:|
| 0–29 | 1.0% |
| 30–69 | 1.5% |
| 70–98 | 2.0% |
| 99 | 100% |

The counter records pulls since the last Mythic before the next pull. Counter 0 is the first pull. Counter 99 guarantees the 100th pull. Starting without a guarantee, the selected character takes at most 200 pulls or 20,000 coins. With a guarantee, it takes at most 100 pulls or 10,000 coins.

## 3. Premium weapon banner

The premium weapon banner mirrors the character rotation. Each featured character's premium signature weapon is featured at the same time. Players select a featured weapon.

The weapon banner follows the character banner's 75/25 rule, off-rotation loss pool, next-Mythic guarantee, and carryover behavior. Selection changes preserve pity and guarantee. Its Mythic counter is separate from the character counter.

| Weapon pull since last Mythic | Mythic chance |
|---|---:|
| 1–14 | 1.0% |
| 15–34 | 1.5% |
| 35–49 | 2.0% |
| 50 | 100% |

The weapon table is one-based. Starting without a guarantee, the selected weapon takes at most 100 pulls. With a guarantee it takes at most 50. Weapon pull pricing remains to be specified.

## 4. Character and weapon investment

Acquiring a character also grants their standard signature weapon. Characters can equip only their own signature weapons. A premium signature weapon provides an exclusive passive from its first copy.

Characters, standard weapons, and premium weapons each support four duplicates, for five copies total. Standard weapon duplicates are acquired using a specific item earned from Legendary drops.

All progression percentages add against the character's original release budget.

| Copies | Character bonus | Standard weapon value | Premium weapon value |
|---|---:|---:|---:|
| 1 | 0% | 80% | 100% |
| 2 | 50% | 85% | 125% |
| 3 | 100% | 90% | 150% |
| 4 | 150% | 95% | 175% |
| 5 | 200% | 100% | 200% |

Only one weapon is equipped. Add its value to the character duplicate bonus to obtain the effective percentage of the release budget.

| Character copies | Max standard weapon | Max premium weapon |
|---|---:|---:|
| 1 | 100% | 200% |
| 2 | 150% | 250% |
| 3 | 200% | 300% |
| 4 | 250% | 350% |
| 5 | 300% | 400% |

A new character with their first standard weapon has 80% of their release budget. A fully upgraded standard weapon reaches 100% with no character duplicates. A first-copy premium weapon reaches 100% and unlocks its passive. The specific scaling of individual premium passives remains to be defined.

## 5. Patch progression

A patch lasts 28 days and introduces one character. New character and enemy budgets increase by 5 percentage points of the original reference budget each patch. Existing characters retain their original release stats.

Using a reference release budget of 100% and counting the first patch as zero elapsed patches,

`release_budget = 100% + 5% × elapsed_patches`

For a given character, multiply the release budget by the sum of the equipped weapon value and character duplicate bonus. The two percentages describe different stages of progression. Apply normal stat rounding after calculating the effective budget, following the [Value Standard](Value%20Standard.md).

| Elapsed patches | Elapsed days | New release budget | First standard copy |
|---|---:|---:|---:|
| 0 | 0 | 100% | 80% |
| 1 | 28 | 105% | 84% |
| 5 | 140 | 125% | 100% |
| 13 | 364 | 165% | 132% |
| 26 | 728 | 230% | 184% |
| 52 | 1,456 | 360% | 288% |

The existing character allocation remains the reference for its stat identity. Rune bonuses and caps need explicit integration rules before implementation. See the [Stat Budget Standard](Stat%20Budget%20Standard.md) and [Rune System Standard](Rune%20System%20Standard.md).

## 6. Older character quality of life

When an older character needs 300% investment to remain competitive with the current release budget, they receive quality-of-life changes. Their original base stats remain unchanged.

Review targeting, resource management, ability interactions and mechanical reliability while preserving the character's identity. Evaluate changes through Reborn performance testing against current encounters. The exact benchmark and comparison investment for triggering the review remain to be finalized.

For illustration, if the comparison is a new character at 80% against an older character at 300% of their original budget, the budgets meet after 55 patches, or 1,540 days. This is a raw stat comparison and does not establish combat equivalence.

## 7. Launch and coin rewards

Launch targets 16 characters. Soul is granted at the start, leaving 15 characters to acquire. Banners rotate every 14 days. Each 28-day patch has two phases.

The following are minimum coin rewards per phase. Pull equivalents use the character banner price of 100 coins.

| Patch type | Coins per phase | Permanent rewards | Event rewards | Pulls per patch |
|---|---:|---:|---:|---:|
| Minor | 2,500 | 1,250 | 1,250 | 50 |
| Major | 5,000 | 2,500 | 2,500 | 100 |
| Celebratory | 5,000 | 0 | 5,000 | 100 |
| Launch 1.0 | 10,000 | 5,000 | 5,000 | 200 |

Major patches include 1.0, 2.0 and 3.0. Ordinary minor patches include 1.1 and 1.2. Celebratory patches include 1.9, 2.9 and 3.9. Launch 1.0 uses its own reward amount in place of the major amount.

All earned coins remain in the player’s balance until spent. Permanent rewards remain available through permanent content. Limited event rewards can be earned only while their associated events are active. The event ends without removing coins already earned.

## 8. Coin top-ups

One coin costs US $0.005 (half a cent). A character pull costs 100 coins, equivalent to US $0.50 at the regular top-up rate. The maximum top-up is US $100.

| Top-up | Base coins | Coins with first top-up bonus |
|---|---:|---:|
| $20 | 4,000 | 8,000 |
| $40 | 8,000 | 16,000 |
| $60 | 12,000 | 24,000 |
| $80 | 16,000 | 32,000 |
| $100 | 20,000 | 40,000 |

The first top-up provides double the base coin value. Whether the bonus applies once per denomination or once per account remains open. The last column shows the amount when the bonus applies to that purchase.

## 9. Acquisition cost examples

At the regular top-up rate, 100 coins equal US $0.50. These ceilings start at zero pity without a selection guarantee and assume a loss on each first Mythic. Earned coins and first top-up bonuses reduce the amount that must be purchased.

| Character goal | Maximum pulls | Coins | Regular price equivalent |
|---|---:|---:|---:|
| Any Mythic | 100 | 10,000 | $50 |
| Selected character | 200 | 20,000 | $100 |
| Five selected character copies | 1,000 | 100,000 | $500 |

If the weapon banner also costs 100 coins per pull, a selected premium weapon takes at most 100 pulls, or 10,000 coins ($50). Five copies take at most 500 pulls, or 50,000 coins ($250). A fully invested character with five premium weapon copies would then cost at most 150,000 coins ($750) at the regular rate. Weapon pricing remains open.

Launch phase rewards total at least 20,000 coins across both phases. Earning all of those rewards covers one selected character from zero pity in the worst case. Minor patches provide at least 5,000 coins per patch, and major and celebratory patches provide at least 10,000 each.

The doubled $100 first top-up provides 40,000 coins, equivalent to 400 character pulls. It covers two selected characters at worst-case pity when the bonus applies.

## 10. Open design decisions

- First top-up bonus eligibility and any reset schedule.
- Legendary drop rate, rewards and quantities of the standard weapon upgrade item.
- Epic counter reset rules and how higher-rarity drops interact with its guarantee.
- Weapon pull cost and whether banners share the same coin currency.
- Distribution within off-rotation pools and behavior if an eligible pool is empty.
- Compensation for copies acquired after the duplicate cap.
- Premium passive scaling at each duplicate level.
- How patch scaling interacts with Runes, critical chance caps, Speed and other stat limits.
- The benchmark used to trigger the 300% quality-of-life review.

## 11. Implementation status

This document records the design. The current Reborn combat engine and rating workflow have not been updated to implement gacha, inventory, currencies, or patch progression. Acquisition and combat progression should be validated separately when implementation begins.
